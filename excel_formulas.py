"""Add editable Excel calculations to the application's existing XLSX layout.

The initial Python results are retained as OOXML formula caches so data-only
readers (including the previous-export comparison) can read a fresh download.
Excel recalculates the formulas when opened and whenever inputs change.
"""
import io
import math
import zipfile
from xml.etree import ElementTree as ET

import pandas as pd
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.workbook.properties import CalcProperties
from openpyxl.worksheet.datavalidation import DataValidation


def add_formulas(book, frame, metadata, referral, defaults):
    book.calculation = CalcProperties(calcMode='autoNoTable', fullCalcOnLoad=True,
                                      forceFullCalc=True, iterate=True,
                                      iterateCount=100, iterateDelta=.001)
    sheet = book['ASIN Results']
    columns = {name: get_column_letter(i) for i, name in enumerate(frame.columns, 1)}
    caches = {}

    def put(row, name, expression):
        cell = sheet[f'{columns[name]}{row}']
        cell.value = '=' + expression
        cell.number_format = '#,##0.00'
        cell.alignment = Alignment(horizontal='right', vertical='center')
        value = frame.iloc[row-2][name]
        caches[cell.coordinate] = None if pd.isna(value) else value

    # Comparison exports have a deliberately smaller schema. Their changes
    # still recalculate from the current and previous values in that workbook.
    for name in frame.columns:
        if name.endswith(' — change'):
            base = name.removesuffix(' — change')
            prior = base + ' — previous'
            if base in columns and prior in columns:
                for row in range(2, len(frame)+2):
                    a, b = f'{columns[base]}{row}', f'{columns[prior]}{row}'
                    put(row, name, f'IF(COUNT({a},{b})=2,{a}-{b},"")')

    required = {'PURCHASE PRICE IN USD', 'PURCHASE IN AUD', 'PACKAGE WEIGHT IN GRAMS',
                'PACKAGE WEIGHT IN KG', 'Fulfilment Method', 'Fulfilment Adjustment',
                'SELLING PRICE IN AUD', 'OUR APPLIED SELLING PRICE IN AUD',
                'REFERRAL FEE AUD', 'REFERRAL FEE % CRITERIA', 'CLOSING FEE AUD',
                'FBA FEE AUD', 'TOTAL COMMISSION AUD', 'Duties %', 'Duties Charges',
                'GST AUD on Selling Price', 'IMPORT COST LOGISTICS', 'TOTAL COST',
                'P & L (AUD)', 'Matched category'}
    if not required.issubset(columns):
        return caches

    assumptions = book.create_sheet('Assumptions', 1)
    rules = book.create_sheet('Referral rules', 2)

    def prepare(tab, title, headers):
        tab.sheet_view.showGridLines = False
        tab.column_dimensions['A'].width = 2
        tab['B2'] = title
        tab['B2'].font = Font(name='Arial', size=14)
        for row in tab.iter_rows(min_row=2, max_row=2, min_col=2, max_col=len(headers)+1):
            for cell in row:
                cell.border = Border(bottom=Side(style='thin', color='CBD5E1'))
        tab['B3'] = tab.title
        for col, header in enumerate(headers, 2):
            cell = tab.cell(5, col, header)
            cell.fill = PatternFill('solid', fgColor='172B4D')
            cell.font = Font(name='Arial', size=10, bold=True, color='FFFFFF')
            cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        tab.row_dimensions[5].height = 30

    prepare(assumptions, 'Profitability settings', ['Setting', 'Value'])
    settings_refs = {}
    labels = {'usd_to_aud':'AUD per USD', 'logistics_aud_per_kg':'Logistics AUD per kg',
              'fba_adjustment':'FBA adjustment AUD', 'fbm_adjustment':'FBM adjustment AUD',
              'amazon_adjustment':'Amazon adjustment AUD'}
    metadata = metadata or {}
    for row, (key, default) in enumerate(defaults.items(), 6):
        value = float(metadata.get(key, default))
        if not math.isfinite(value) or (key in ('usd_to_aud', 'logistics_aud_per_kg') and value <= 0):
            raise ValueError(f'Invalid Excel setting: {key}')
        assumptions.cell(row, 2, labels[key])
        assumptions.cell(row, 3, value).number_format = '0.00'
        assumptions.cell(row, 3).fill = PatternFill('solid', fgColor='FFF2CC')
        settings_refs[key] = f"'Assumptions'!$C${row}"
    assumptions['B12'] = 'Change prices, weight, fees and duty % in ASIN Results. Change shared settings here.'
    assumptions['B13'] = 'Status, errors and category mappings describe the app export. Remap categories in the app.'
    assumptions.column_dimensions['B'].width = 34
    assumptions.column_dimensions['C'].width = 20

    prepare(rules, 'Category referral fees', ['Amazon fee category', 'Criteria', 'Rule type',
                                             'Flat rate', 'Threshold AUD', 'Rate at or below', 'Rate above'])
    rule_rows = {}
    for row, (category, rule) in enumerate(referral['fee_rules'].items(), 6):
        rule_rows[category] = row
        for col, value in enumerate([category, rule['description'], rule['type'], rule.get('rate'),
                                     rule.get('threshold_aud'), rule.get('rate_at_or_below'),
                                     rule.get('rate_above')], 2):
            rules.cell(row, col, value)
        for col in (5, 7, 8):
            rules.cell(row, col).number_format = '0.0%'
    for col, width in {'B':52, 'C':68, 'D':26, 'E':14, 'F':19, 'G':21, 'H':17}.items():
        rules.column_dimensions[col].width = width
    rules.freeze_panes = 'D6'
    rules.auto_filter.ref = f'B5:H{rules.max_row}'

    # Match the already-resolved category, including the user's custom aliases.
    by_label = {key.casefold(): mapping['amazon_category']
                for key, mapping in referral['category_mappings'].items()}
    for row in range(2, len(frame)+2):
        def ref(name):
            return f'{columns[name]}{row}'

        def numeric(name, dependencies, expression, condition=''):
            refs = ','.join(dependencies)
            gate = f'COUNT({refs})={len(dependencies)}'
            if condition:
                gate = f'AND({gate},{condition})'
            put(row, name, f'IF({gate},{expression},"")')

        us, grams = ref('PURCHASE PRICE IN USD'), ref('PACKAGE WEIGHT IN GRAMS')
        aud, kg = ref('PURCHASE IN AUD'), ref('PACKAGE WEIGHT IN KG')
        selling, adjustment = ref('SELLING PRICE IN AUD'), ref('Fulfilment Adjustment')
        applied, method = ref('OUR APPLIED SELLING PRICE IN AUD'), ref('Fulfilment Method')
        fx, logistics = settings_refs['usd_to_aud'], settings_refs['logistics_aud_per_kg']
        numeric('PURCHASE IN AUD', [us, fx], f'{us}*{fx}', f'{us}>0,{fx}>0')
        numeric('PACKAGE WEIGHT IN KG', [grams], f'{grams}/1000', f'{grams}>0')
        am, fba, fbm = (settings_refs[k+'_adjustment'] for k in ('amazon','fba','fbm'))
        put(row, 'Fulfilment Adjustment',
            f'IF(AND({method}="Amazon",COUNT({am})=1),{am},'
            f'IF(AND({method}="FBA",COUNT({fba})=1),{fba},'
            f'IF(AND({method}="FBM",COUNT({fbm})=1),{fbm},"")))')
        numeric('OUR APPLIED SELLING PRICE IN AUD', [selling, adjustment],
                f'{selling}+{adjustment}', f'{selling}>0,{selling}+{adjustment}>0')
        category = by_label.get(str(frame.iloc[row-2]['Matched category']).casefold())
        if category:
            rr, rule = rule_rows[category], referral['fee_rules'][category]
            rate = lambda col: f"'Referral rules'!${col}${rr}"
            # Descriptions retain the supplied criteria; fee amounts use the
            # same tier boundaries as the Python engine.
            put(row, 'REFERRAL FEE % CRITERIA', rate('C'))
            sheet[ref('REFERRAL FEE % CRITERIA')].number_format = 'General'
            sheet[ref('REFERRAL FEE % CRITERIA')].alignment = Alignment(horizontal='left', vertical='center')
            if rule['type'] == 'flat':
                deps = [applied, rate('E')]
                fee = f'{applied}*{rate("E")}'
            else:
                threshold, low, high = (rate(c) for c in ('F','G','H'))
                deps = [applied, threshold, low, high]
                fee = (f'{applied}*IF({applied}<={threshold},{low},{high})'
                       if rule['type'] == 'whole_price_threshold' else
                       f'MIN({applied},{threshold})*{low}+MAX({applied}-{threshold},0)*{high}')
            numeric('REFERRAL FEE AUD', deps, fee)
        else:
            put(row, 'REFERRAL FEE AUD', '""')
        closing, fba_fee, referral_fee = (ref(n) for n in ('CLOSING FEE AUD','FBA FEE AUD','REFERRAL FEE AUD'))
        commission, duty_pct = ref('TOTAL COMMISSION AUD'), ref('Duties %')
        duty, gst, shipping, total, profit = (ref(n) for n in ('Duties Charges','GST AUD on Selling Price',
                                                            'IMPORT COST LOGISTICS','TOTAL COST','P & L (AUD)'))
        numeric('TOTAL COMMISSION AUD', [referral_fee, closing, fba_fee],
                f'SUM({referral_fee},{closing},{fba_fee})', f'{closing}>=0,{fba_fee}>=0')
        numeric('Duties Charges', [aud, duty_pct], f'{aud}*{duty_pct}/100', f'{duty_pct}>=0')
        numeric('GST AUD on Selling Price', [applied], f'{applied}*10/110')
        numeric('IMPORT COST LOGISTICS', [kg, logistics], f'{kg}*{logistics}', f'{logistics}>0')
        numeric('TOTAL COST', [aud, commission, duty, gst, shipping],
                f'SUM({aud},{commission},{duty},{gst},{shipping})')
        numeric('P & L (AUD)', [applied, total], f'{applied}-{total}')
        for name, denominator in [('Profit margin %', applied), ('ROI % (on total cost)', total)]:
            if name in columns:
                numeric(name, [profit, denominator], f'IFERROR({profit}/{denominator}*100,"n.a.")')
                sheet[ref(name)].number_format = '0.00"%"'

    inputs = ['PURCHASE PRICE IN USD','SELLING PRICE IN AUD','PACKAGE WEIGHT IN GRAMS',
              'Fulfilment Method','CLOSING FEE AUD','FBA FEE AUD','Duties %']
    for name in inputs:
        for row in range(2, len(frame)+2):
            sheet[f'{columns[name]}{row}'].fill = PatternFill('solid', fgColor='FFF2CC')
    if len(frame):
        validation = DataValidation(type='list', formula1='"Amazon,FBA,FBM"', allow_blank=True)
        validation.showErrorMessage = True
        validation.error = 'Choose Amazon, FBA or FBM.'
        sheet.add_data_validation(validation)
        validation.add(f'{columns["Fulfilment Method"]}2:{columns["Fulfilment Method"]}{len(frame)+1}')
    for tab in (assumptions, rules):
        for row in tab.iter_rows(min_row=3):
            for cell in row:
                if cell.row != 5:
                    cell.font = Font(name='Arial', size=10)
                    cell.alignment = Alignment(vertical='center', horizontal='right' if isinstance(cell.value,(int,float)) else 'left')
        tab.print_area = 'A1'
    return caches


def with_formula_caches(content, caches):
    """Populate the standard OOXML <v> cache without altering formula text."""
    if not caches:
        return content
    ns = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    ET.register_namespace('', ns)
    output = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(content)) as source, zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as target:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename == 'xl/worksheets/sheet1.xml':
                tree = ET.fromstring(data)
                for cell in tree.iter(f'{{{ns}}}c'):
                    address = cell.get('r')
                    if address not in caches or cell.find(f'{{{ns}}}f') is None:
                        continue
                    value = caches[address]
                    cached = cell.find(f'{{{ns}}}v')
                    if cached is None:
                        cached = ET.SubElement(cell, f'{{{ns}}}v')
                    if isinstance(value, str):
                        cell.set('t', 'str')
                        cached.text = value
                    else:
                        cell.attrib.pop('t', None)
                        cached.text = None if value is None else str(value)
                data = ET.tostring(tree, encoding='utf-8')
            target.writestr(item, data)
    return output.getvalue()
