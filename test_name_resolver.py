import copy
import json
import unittest
import pandas as pd
from engine import load_rules, normalize_research, calculate, calculate_single, Settings, InputError
from name_resolver import NameResolver, MappingError, normalize_name, empty_mappings, unresolved_names
from test_engine import fixture


class ResolverTests(unittest.TestCase):
    def setUp(self):
        self.referral, self.duty = load_rules()
        self.r = NameResolver(self.referral, self.duty)

    def test_formats_unicode_punctuation_and_case(self):
        for value in ['FOOD_SLICER', ' food slicer ', 'Food-Slicer', 'Food/Slicer',
                      'FoodSlicer', 'Food\u00a0Slicer', 'FOOD___SLICER', 'ＦＯＯＤ＿ＳＬＩＣＥＲ', 'Food\u200b_Slicer']:
            with self.subTest(value=value):
                self.assertEqual(self.r.resolve('subcategory', value).target, 'food_slicer')
        for value in ['Health and Personal Care', 'Health & Personal Care', 'HEALTH_AND_PERSONAL_CARE']:
            self.assertEqual(self.r.resolve('category', value).target, 'health & personal care')
        self.assertEqual(normalize_name('Home Décor'), normalize_name('Home Decor'))

    def test_canonical_labels_keep_the_original_rate(self):
        for target, entry in self.duty['subcategories'].items():
            if normalize_name(target) not in ('', '0', 'n a', 'na', 'nan', 'none', 'null'):
                self.assertEqual(self.r.resolve('subcategory', target.upper()).target, target)

    def test_known_aliases_and_official_category_labels(self):
        self.assertEqual(self.r.resolve('category', 'Health, Household & Personal Care').target, 'health & personal care')
        self.assertEqual(self.r.resolve('category', 'Kitchen & Dining').target, 'kitchen')
        match = self.r.resolve('category', 'Consumer Electronics')
        self.assertEqual(self.referral['category_mappings'][match.target]['amazon_category'], 'Consumer Electronics')
        self.assertEqual(self.r.resolve('subcategory', 'Herbal Supplements').target, 'herbal_supplement')

    def test_similar_or_ambiguous_names_are_not_guessed(self):
        for kind, value in [('category', 'Lighting'), ('subcategory', 'Multivitamins & Minerals'),
                             ('subcategory', 'MOUTHWATCHERS'), ('subcategory', 'L-Arginine Nutritional Supplements'),
                             ('subcategory', 'Vitamin B Supplements')]:
            self.assertIsNone(self.r.resolve(kind, value).target)
        duty = copy.deepcopy(self.duty)
        duty['subcategories']['foo_bar'] = {'duty_percent': 0, 'label':'FOO_BAR', 'first_source_row':1}
        duty['subcategories']['foo-bar'] = {'duty_percent': 5, 'label':'FOO-BAR', 'first_source_row':2}
        r = NameResolver(self.referral, duty)
        self.assertEqual(r.resolve('subcategory', 'Foo  Bar').method, 'Ambiguous')
        self.assertIsNone(r.resolve('subcategory', 'Foo  Bar').target)
        self.assertEqual(r.resolve('subcategory', 'FOO_BAR').target, 'foo_bar')
        self.assertEqual(r.resolve('subcategory', 'FOO-BAR').target, 'foo-bar')

    def test_custom_mappings_round_trip_merge_remove_and_validation(self):
        custom = empty_mappings()
        custom['category']['My kitchen department'] = 'kitchen'
        custom['subcategory']['Multivitamins & Minerals'] = 'nutritional_supplement'
        saved = self.r.merge(custom)
        imported = json.loads(json.dumps(saved))
        r = NameResolver(self.referral, self.duty, imported)
        self.assertEqual(r.resolve('category', 'MY_KITCHEN_DEPARTMENT').target, 'kitchen')
        self.assertEqual(r.resolve('subcategory', 'Multivitamins and Minerals').method, 'Your mapping')
        self.assertIsNone(self.r.resolve('subcategory', 'Multivitamins & Minerals').target)  # session isolation
        for invalid in [dict(version=2), {'category':{'foo':'not-a-category'}},
                        {'subcategory':{'#N/A':'vitamin'}}, {'category':{'Kitchen':'beauty'}},
                        {'category':{'foo-bar':'kitchen','foo_bar':'beauty'}}, {'categorry': {}}]:
            with self.subTest(invalid=invalid), self.assertRaises(MappingError):
                self.r.merge(invalid)
        self.assertEqual(NameResolver(self.referral, self.duty, self.r.merge(empty_mappings(),replace=True)).mappings, empty_mappings())

    def test_research_headers_and_explicit_column_mapping(self):
        for sub in ['SUB-CATEGORY', 'Sub_Category', 'subcategory', 'Product Type', 'productType']:
            frame = pd.DataFrame([{'ASIN':'B000000001','CATEGORY':'Kitchen & Dining',sub:'Food Slicer'}])
            out = normalize_research(frame)
            self.assertEqual(out.iloc[0]['Sub-category'], 'Food Slicer')
        frame = pd.DataFrame([{'Product ID':'B000000001','Department':'Kitchen','Kind':'FOOD_SLICER'}])
        out = normalize_research(frame, {'ASIN':'Product ID','Category':'Department','Sub-category':'Kind'})
        self.assertEqual(out.iloc[0].ASIN,'B000000001')
        duplicate = pd.DataFrame([{'ASIN':'B000000001','Category':'Kitchen','CATEGORY':'Beauty','SUB-CATEGORY':'FOOD_SLICER'}])
        with self.assertRaises(InputError):
            normalize_research(duplicate)
        with self.assertRaises(InputError):
            normalize_research(frame, {'ASIN':'Product ID','Category':'Department','Sub-category':'Department'})

    def test_bulk_and_single_agree_preserve_names_and_apply_mappings(self):
        research, us, au, fees, details = fixture()
        research.loc[0,'Category'] = 'Kitchen & Dining'
        research.loc[0,'Sub-category'] = 'Food Slicer'
        bulk = calculate(research, us, au, fees, details).iloc[0]
        self.assertEqual(bulk.Status,'Ready')
        self.assertEqual(bulk['Category'],'Kitchen & Dining')
        self.assertEqual(bulk['Sub-category'],'Food Slicer')
        self.assertEqual(bulk['Matched sub-category'],'FOOD_SLICER')
        args = dict(asin_value='B000000001', category='Kitchen & Dining', subcategory='Food Slicer',
                    us_price=20,au_price=66,fulfilment='Amazon',package_weight_g=750,fba_fee=8.88,closing_fee=0)
        single = calculate_single(**args).iloc[0]
        self.assertAlmostEqual(bulk['P & L (AUD)'],single['P & L (AUD)'])
        args['subcategory'] = 'Unfamiliar product'
        unknown = calculate_single(**args).iloc[0]
        self.assertEqual(unknown.Status,'Needs mapping')
        self.assertTrue(pd.isna(unknown['P & L (AUD)']))
        custom = empty_mappings()
        custom['subcategory']['Unfamiliar product'] = 'food_slicer'
        fixed = calculate_single(**args,name_mappings=custom).iloc[0]
        self.assertEqual(fixed.Status,'Ready')
        self.assertEqual(fixed['Sub-category match'],'Your mapping')
        self.assertAlmostEqual(fixed['P & L (AUD)'], single['P & L (AUD)'])

    def test_first_duty_rate_is_retained_and_issues_are_deduplicated(self):
        name = 'ART CRAFT KIT'
        match = self.r.resolve('subcategory',name)
        self.assertEqual(match.target,'art_craft_kit')
        self.assertEqual(self.duty['subcategories'][match.target]['duty_percent'],5)
        issues = unresolved_names(self.r,[{'kind':'category','name':'unfamiliar','count':3},
                                          {'kind':'category','name':'unfamiliar','count':2}])
        self.assertEqual(len(issues),1)
        self.assertEqual(issues[0]['count'],5)


if __name__=='__main__':
    unittest.main()
