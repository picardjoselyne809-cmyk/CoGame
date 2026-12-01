import unittest

from co.api_contracts import model_selection


class ApiContractTests(unittest.TestCase):
    def test_valid_selection(self):
        self.assertEqual(model_selection({'service': 'lab', 'model': 'chat-a'}), ('lab', 'chat-a'))

    def test_clear_selection_is_allowed(self):
        self.assertEqual(model_selection({'service': None, 'model': None}), (None, None))

    def test_invalid_shape_and_values_are_rejected(self):
        for payload in ([], {'service': ''}, {'service': 'lab'}, {'service': 'lab', 'model': ''}):
            with self.subTest(payload=payload):
                with self.assertRaises(ValueError):
                    model_selection(payload)

    def test_unexpected_payload_type_is_rejected(self):
        with self.assertRaises(ValueError):
            model_selection(None)
