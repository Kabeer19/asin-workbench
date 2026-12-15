import io
from dataclasses import asdict
import unittest

import openpyxl
import pandas as pd

from engine import Settings, calculate, calculate_single, compare_prices, excel_bytes, read_table
from test_engine import fixture


class ExcelFormulaTests(unittest.TestCase):
    def book(self, frame, settings=Settings()):
        content = excel_bytes(frame, asdict(settings))
        return (openpyxl.load_workbook(io.BytesIO(content)),
                openpyxl.load_workbook(io.BytesIO(content), data_only=True), content)

    def test_bulk_filtered_and_reordered_keep_values_and_row_references(self):
        source = calculate(*fixture()).iloc[[2, 0]]
        book, cached, content = self.book(source)
        sheet = book['ASIN Results']
        columns = {c.value: c.column_letter for c in sheet[1]}
        for row, (_, record) in enumerate(source.iterrows(), 2):
            for name in ('PURCHASE IN AUD', 'OUR APPLIED SELLING PRICE IN AUD',
                         'REFERRAL FEE AUD', 'TOTAL COMMISSION AUD', 'Duties Charges',
                         'GST AUD on Selling Price', 'IMPORT COST LOGISTICS','TOTAL COST','P & L (AUD)'):
                address = f'{columns[name]}{row}'
                self.assertEqual(sheet[address].data_type, 'f')
                self.assertAlmostEqual(cached['ASIN Results'][address].value, record[name])
            self.assertIn(f'E{row}', sheet[f'F{row}'].value)
            self.assertEqual(sheet[f'A{row}'].value, record.ASIN)
        self.assertEqual(sheet['E2'].data_type, 'n')
        self.assertEqual(sheet[f'{columns["CLOSING FEE AUD"]}2'].value, 0)
        self.assertTrue(compare_prices(source, read_table(content, 'previous.xlsx'))
                        .filter(like='— change').abs().lt(1e-8).all().all())
        self.assertEqual(book.calculation.calcMode, 'autoNoTable')
        self.assertTrue(book.calculation.fullCalcOnLoad)

    def test_single_and_custom_settings(self):
        settings = Settings(usd_to_aud=1.6, logistics_aud_per_kg=12, amazon_adjustment=-2)
        frame = calculate_single(asin_value='B000000001', category='Beauty', subcategory='FOOD_SLICER',
                                 us_price=20, au_price=22, fulfilment='Amazon', package_weight_g=750,
                                 fba_fee=0, closing_fee=0, settings=settings)
        book, cached, _ = self.book(frame, settings)
        self.assertEqual(book['Assumptions']['C6'].value, 1.6)
        sheet = book['ASIN Results']
        columns = {c.value:c.column_letter for c in sheet[1]}
        for name in ('Profit margin %', 'ROI % (on total cost)'):
            self.assertEqual(sheet[f'{columns[name]}2'].data_type, 'f')
            self.assertAlmostEqual(cached['ASIN Results'][f'{columns[name]}2'].value, frame.iloc[0][name])
        self.assertIn('<=', sheet['N2'].value)

    def test_missing_inputs_unknown_mapping_and_empty_export(self):
        inputs = list(fixture())
        inputs[0].loc[0, 'Category'] = 'Unknown department'
        inputs[1].loc[1, 'BuyBoxPrices'] = ''
        frame = calculate(*inputs)
        book, cached, _ = self.book(frame)
        columns = {c.value:c.column_letter for c in book['ASIN Results'][1]}
        self.assertIsNone(cached['ASIN Results'][f'{columns["P & L (AUD)"]}2'].value)
        self.assertIsNone(cached['ASIN Results'][f'{columns["P & L (AUD)"]}3'].value)
        self.assertEqual(book['ASIN Results']['N2'].value, '=""')
        self.book(frame.iloc[:0])

    def test_comparison_deltas_and_literal_input_safety(self):
        frame = calculate(*fixture())
        comparison = compare_prices(frame, frame)
        book, cached, _ = self.book(comparison)
        sheet = book['ASIN Results']
        for cell in sheet[2]:
            if sheet.cell(1, cell.column).value.endswith(' — change'):
                self.assertEqual(cell.data_type, 'f')
                self.assertEqual(cached['ASIN Results'][cell.coordinate].value, 0)
        book, _, _ = self.book(pd.DataFrame({'ASIN':['=1+2']}))
        self.assertEqual(book['ASIN Results']['A2'].data_type, 's')
        self.assertEqual(book['ASIN Results']['A2'].value, "'=1+2")


if __name__ == '__main__':
    unittest.main()
