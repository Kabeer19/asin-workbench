import json
from pathlib import Path
import unittest
from streamlit.testing.v1 import AppTest
from test_engine import fixture
from name_resolver import empty_mappings


def app():
    return AppTest.from_file(str(Path(__file__).with_name('app.py')), default_timeout=30).run()


def button(at, label):
    return next(b for b in at.button if b.label == label)


class MappingUITests(unittest.TestCase):
    def test_single_custom_names_mapping_and_automatic_recalculation(self):
        at = app()
        # AppTest 1.66 does not serialize newly typed selectbox options. Stage the
        # submitted payload; typed-option entry is additionally checked in browser QA.
        at.session_state['single_calculated_inputs'] = dict(asin_value='B000000001',
            category='My Kitchen Department', subcategory='My Slicer Type', fulfilment='Amazon',
            us_price=20.0, au_price=66.0, package_weight_g=750.0, fba_fee=8.88, closing_fee=0.0,
            sales_rank='', brand='')
        at.run()
        self.assertFalse(at.exception)
        self.assertEqual(len(at.metric),0)
        self.assertTrue(at.warning)
        at.selectbox(key='mapping_issue_target_category').set_value('kitchen')
        button(at,'Apply mapping').click().run()
        self.assertFalse(at.exception)
        at.selectbox(key='mapping_issue_target_subcategory').set_value('food_slicer')
        button(at,'Apply mapping').click().run()
        self.assertFalse(at.exception)
        self.assertEqual(len(at.metric),4)
        self.assertEqual(at.metric[0].value,'AUD 65.00')
        self.assertEqual(at.session_state['name_mappings']['category']['My Kitchen Department'],'kitchen')
        # Removing a mapping invalidates the last calculated result immediately.
        at.selectbox(key='mapping_remove_choice').set_value(0).run()
        button(at,'Remove selected mapping').click().run()
        self.assertFalse(at.exception)
        self.assertEqual(len(at.metric),0)

    def test_bulk_header_variants_mapping_and_cache_invalidation(self):
        at = app()
        frames = list(fixture())
        frames[0].loc[0,'Sub-category'] = 'Unfamiliar Slicer'
        frames[0] = frames[0].rename(columns={'Category':'CATEGORY','Sub-category':'SUB_CATEGORY'})
        for widget_key, frame in zip(['research','us','au','fees','details'], frames):
            at.file_uploader(key=widget_key).set_value((f'{widget_key}.csv',frame.to_csv(index=False).encode(),'text/csv'))
        at.run()
        self.assertFalse(at.exception)
        self.assertEqual([m.value for m in at.metric],['3','2','2','1'])
        at.selectbox(key='mapping_issue_target_subcategory').set_value('food_slicer')
        button(at,'Apply mapping').click().run()
        self.assertFalse(at.exception)
        self.assertEqual([m.value for m in at.metric],['3','3','3','0'])
        self.assertEqual(at.session_state['name_mappings']['subcategory']['Unfamiliar Slicer'],'food_slicer')

    def test_mapping_import_is_atomic_and_sessions_are_separate(self):
        at = app()
        saved = empty_mappings()
        saved['subcategory']['Unlisted Product'] = 'vitamin'
        at.file_uploader(key='mapping_import').set_value(('names.json',json.dumps(saved).encode(),'application/json')).run()
        button(at,'Import mappings').click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state['name_mappings'],saved)
        invalid = empty_mappings()
        invalid['category']['Good name'] = 'kitchen'
        invalid['subcategory']['Bad name'] = 'DOES_NOT_EXIST'
        at.file_uploader(key='mapping_import').set_value(('invalid.json',json.dumps(invalid).encode(),'application/json')).run()
        button(at,'Import mappings').click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state['name_mappings'],saved)
        self.assertTrue(at.error)
        self.assertEqual(app().session_state['name_mappings'],empty_mappings())

    def test_manual_header_selection_with_research_only(self):
        at = app()
        frame = fixture()[0].rename(columns={'ASIN':'Product ID','Category':'Department','Sub-category':'Product group'})
        at.file_uploader(key='research').set_value(('custom.csv',frame.to_csv(index=False).encode(),'text/csv')).run()
        self.assertFalse(at.exception)
        for field, value in [('ASIN','Product ID'), ('Sub-category','Product group'), ('Category','Department')]:
            next(w for w in at.selectbox if w.label == field + ' source column').set_value(value)
        at.run()
        self.assertFalse(at.exception)
        self.assertTrue(at.session_state['bulk_name_inputs'])


if __name__=='__main__':
    unittest.main()
