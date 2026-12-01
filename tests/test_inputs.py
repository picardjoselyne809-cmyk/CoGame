import csv
import io
import unittest

from co.inputs import HEADERS, parse


def csv_bytes(rows, *, bom=True):
    stream = io.StringIO(newline='')
    csv.writer(stream, lineterminator='\n').writerows(rows)
    encoding = 'utf-8-sig' if bom else 'utf-8'
    return stream.getvalue().encode(encoding)


class InputParsingBoundaryTests(unittest.TestCase):
    def test_valid_csv_accepts_bom_and_ignores_blank_rows(self):
        rows, errors = parse('csv', csv_bytes([
            HEADERS,
            ['d11', 'Revenue', '2025', '12.5', 'USD', 'source-a'],
            ['', '', '', '', '', ''],
        ]), 'd11')
        self.assertEqual(errors, [])
        self.assertEqual(rows[0]['value'], 12.5)
        self.assertTrue(rows[0]['locator'].startswith('CSV '))

    def test_duplicate_or_missing_headers_are_reported_without_rows(self):
        headers = HEADERS[:-1] + [HEADERS[0]]
        rows, errors = parse('csv', csv_bytes([headers, ['d11'] * len(headers)]), 'd11')
        self.assertEqual(rows, [])
        self.assertTrue(errors)
        self.assertIn(HEADERS[-1], errors[0])

    def test_missing_cells_and_entity_mismatch_are_reported_independently(self):
        rows, errors = parse('csv', csv_bytes([
            HEADERS,
            ['d11', 'Revenue', '2025', '', 'USD', 'source-a'],
            ['d21', 'Revenue', '2025', '10', 'USD', 'source-b'],
        ]), 'd11')
        self.assertEqual(rows, [])
        self.assertEqual(len(errors), 2)
        self.assertIn(HEADERS[3], errors[0])
        self.assertTrue(errors[1])

    def test_nonfinite_and_non_numeric_values_are_rejected(self):
        for value in ('not-a-number', 'NaN', 'Infinity', '-Infinity'):
            with self.subTest(value=value):
                rows, errors = parse('csv', csv_bytes([
                    HEADERS, ['d11', 'Revenue', '2025', value, 'USD', 'source-a']
                ]), 'd11')
                self.assertEqual(rows, [])
                self.assertTrue(errors)

    def test_empty_and_whitespace_only_inputs_return_a_diagnostic(self):
        for data in (b'', csv_bytes([HEADERS]), b'   \n'):
            with self.subTest(data=data):
                rows, errors = parse('csv', data, 'd11')
                self.assertEqual(rows, [])
                self.assertTrue(errors)

    def test_html_parser_excludes_script_and_style_text(self):
        data = b'<html><head><style>SECRET_STYLE</style></head><body><h1>Visible</h1><script>SECRET_SCRIPT</script></body></html>'
        rows, errors = parse('html', data, 'd11')
        self.assertEqual(errors, [])
        text = ' '.join(row['quote'] for row in rows)
        self.assertIn('Visible', text)
        self.assertNotIn('SECRET_STYLE', text)
        self.assertNotIn('SECRET_SCRIPT', text)

    def test_unsupported_extension_and_malformed_binary_are_rejected(self):
        with self.assertRaises(ValueError):
            parse('exe', b'MZ', 'd11')
        with self.assertRaises(Exception):
            parse('docx', b'not-a-zip', 'd11')


if __name__ == '__main__':
    unittest.main()
