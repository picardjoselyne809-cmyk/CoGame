import csv
import io
import zipfile
from html.parser import HTMLParser

HEADERS = ['主体', '指标', '时期', '值', '单位', '来源']


class PageText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style', 'head'):
            self.hidden += 1
        if tag in ('p', 'div', 'li', 'br', 'h1', 'h2', 'tr'):
            self.parts.append('\n')

    def handle_endtag(self, tag):
        if tag in ('script', 'style', 'head'):
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def parse(ext, data, entity):
    from math import isfinite
    rows, errors = [], []
    stream = io.BytesIO(data)
    if ext in ('xlsx', 'docx'):
        with zipfile.ZipFile(stream) as archive:
            if sum(x.file_size for x in archive.infolist()) > 32_000_000:
                raise ValueError('解压后文件过大')
        stream.seek(0)
    if ext in ('csv', 'xlsx'):
        if ext == 'csv':
            sheets = [('CSV', csv.reader(io.StringIO(data.decode('utf-8-sig')), strict=True))]
        else:
            from openpyxl import load_workbook
            book = load_workbook(stream, read_only=True, data_only=False)
            sheets = [(s.title, s.values) for s in book.worksheets]
        for title, values in sheets:
            header = list(next(values, []))
            missing = [k for k in HEADERS if header.count(k) != 1]
            if missing:
                errors.append(f'{title} 第1行 缺失或重复列：' + '、'.join(missing))
                continue
            for i, row in enumerate(values, 2):
                if not any(str(v or '').strip() for v in row):
                    continue
                loc = f'{title} 第{i}行'
                cells = dict(zip(header, row))
                absent = [k for k in HEADERS if cells.get(k) is None or not str(cells[k]).strip()]
                if absent:
                    errors.append(loc + ' 缺少：' + '、'.join(absent))
                    continue
                try:
                    value = float(cells['值'])
                    if not isfinite(value):
                        raise ValueError()
                except (ValueError, TypeError):
                    errors.append(loc + ' 值必须是有限数字')
                    continue
                if str(cells['主体']).strip() != entity:
                    errors.append(loc + ' 主体与所选稳定标识不匹配')
                    continue
                rows.append(dict(locator=loc, quote=' | '.join(str(cells[k]) for k in HEADERS),
                                 field=str(cells['指标']), value=value, period=str(cells['时期']),
                                 unit=str(cells['单位']), citation=str(cells['来源'])))
    else:
        segments = []
        if ext == 'pdf':
            from pypdf import PdfReader
            for i, page in enumerate(PdfReader(stream).pages, 1):
                segments.append((f'第{i}页', page.extract_text() or ''))
        elif ext == 'docx':
            from docx import Document
            doc = Document(stream)
            segments.extend((f'段落{i}', p.text) for i,p in enumerate(doc.paragraphs,1))
            for n,table in enumerate(doc.tables,1):
                for i,row in enumerate(table.rows,1):
                    segments.append((f'表{n} 行{i}', ' | '.join(c.text for c in row.cells)))
        elif ext in ('html', 'txt'):
            body = data.decode('utf-8-sig')
            if ext == 'html':
                parser = PageText()
                parser.feed(body)
                body = ''.join(parser.parts)
            segments = [(f'正文行{i}', line) for i,line in enumerate(body.splitlines(),1)]
        else:
            raise ValueError('不支持的资料格式')
        rows = [dict(locator=k, quote=v.strip(), value=v.strip()) for k,v in segments if v.strip()]
    if not rows and not errors:
        errors.append('没有可提取的文本或数据行；扫描件需先完成 OCR')
    return rows, errors
