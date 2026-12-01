import json
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from test_evidence import Workflow


class ServerBoundaryTests(Workflow):
    def request(self, path, body, *, token=None):
        headers = {'Content-Type': 'application/json'}
        if token is not None:
            headers['Authorization'] = 'Bearer ' + token
        return urlopen(Request(self.url + path, data=body, headers=headers))

    def test_post_requires_a_valid_bearer_token(self):
        body = json.dumps({'target': 'agent-d11'}).encode()
        for token in (None, 'not-a-real-token'):
            with self.subTest(token=token), self.assertRaises(HTTPError) as context:
                self.request('/roles', body, token=token)
            self.assertEqual(context.exception.code, 403)

    def test_malformed_json_is_a_client_error_not_a_process_failure(self):
        with self.assertRaises(HTTPError) as context:
            self.request('/roles', b'{broken-json', token=self.tokens['agent-d12'])
        self.assertEqual(context.exception.code, 400)
        self.assertIn('error', json.loads(context.exception.read()))

    def test_unknown_get_endpoint_is_not_silently_served(self):
        with self.assertRaises(HTTPError) as context:
            urlopen(self.url + '/does-not-exist')
        self.assertEqual(context.exception.code, 404)


if __name__ == '__main__':
    unittest.main()
