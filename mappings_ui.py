"""Per-session alias editor with portable import/export; never changes fee rates."""
import json
import pandas as pd
import streamlit as st
from name_resolver import NameResolver, MappingError, empty_mappings, unresolved_names, normalize_name, MISSING_LABELS


def current_mappings():
    return st.session_state.setdefault('name_mappings', empty_mappings())


def input_records():
    records = list(st.session_state.get('bulk_name_inputs', []))
    single = st.session_state.get('single_calculated_inputs')
    if single:
        records += [{'kind': 'category', 'name': single.get('category') or '', 'count': 1},
                    {'kind': 'subcategory', 'name': single.get('subcategory') or '', 'count': 1}]
    return records


def apply_alias(resolver, kind, source, target):
    added = empty_mappings()
    added[kind][source] = target
    st.session_state['name_mappings'] = resolver.merge(added)


def render_name_mappings(referral, duty):
    resolver = NameResolver(referral, duty, current_mappings())
    st.subheader('Map names to your saved fee lookups')
    st.write('Formatting variants are matched automatically. Choose the correct lookup entry for unfamiliar names; the same mapping applies to bulk and single-ASIN checks.')
    st.caption('Mappings are kept in this browser session. Download your mapping file to reuse it after a restart or on another device. Each session has its own mappings; no changes are written to the public repository.')
    issues = unresolved_names(resolver, input_records())
    if issues:
        st.warning(f'{len(issues)} distinct names need attention. Missing values must be corrected in the source or form.')
        table = pd.DataFrame([{
            'Field': i['kind'], 'Input name': i['name'] or '(blank)', 'Occurrences': i['count'],
            'Status': i['match'].method,
            'Suggestions (not applied)': ', '.join(resolver.label(i['kind'], t) for t in i['match'].suggestions),
        } for i in issues])
        st.dataframe(table, hide_index=True, width='stretch')
        st.download_button('Download unresolved names', table.to_csv(index=False).encode('utf-8-sig'),
                            'unresolved_names.csv', 'text/csv', key='mapping_unresolved_download')
        candidates = [i for i in issues if normalize_name(i['name']) not in MISSING_LABELS]
        if candidates:
            selected = st.selectbox('Name to map', range(len(candidates)), key='mapping_issue',
                                    format_func=lambda n: f'{candidates[n]["kind"]}: {candidates[n]["name"]}')
            issue = candidates[selected]
            kind = issue['kind']
            if issue['match'].suggestions:
                st.caption('Possible matches—check the meaning and rate before choosing:')
                for target in issue['match'].suggestions:
                    st.caption(f'{resolver.label(kind, target)} — {resolver.detail(kind, target)}')
            with st.form('resolve_unknown_form'):
                target = st.selectbox('Use this lookup entry', resolver.options(kind), index=None,
                                      key=f'mapping_issue_target_{kind}', placeholder='Search all lookup entries…',
                                      format_func=lambda t, kind=kind: f'{resolver.label(kind, t)} — {resolver.detail(kind, t)}')
                apply = st.form_submit_button('Apply mapping', type='primary')
            if apply:
                if target is None:
                    st.error('Choose a lookup entry first.')
                else:
                    try:
                        apply_alias(resolver, kind, issue['name'], target)
                        st.rerun()
                    except MappingError as exc:
                        st.error(str(exc))
    elif input_records():
        st.success('All supplied category and sub-category names resolve to saved entries.')
    else:
        st.info('Upload a research list or submit a single-ASIN check to see unmatched names here. You can also add an alias below.')

    with st.expander('Add a mapping for another name'):
        kind = st.radio('Mapping field', ['category', 'subcategory'], horizontal=True, key='mapping_kind')
        with st.form('new_alias_form'):
            source = st.text_input('Name used in your sheet', key='mapping_source')
            target = st.selectbox('Map to lookup entry', resolver.options(kind), index=None,
                                  key=f'mapping_custom_target_{kind}',
                                  format_func=lambda t, kind=kind: f'{resolver.label(kind, t)} — {resolver.detail(kind, t)}')
            add = st.form_submit_button('Save mapping')
        if add:
            if not source.strip() or target is None:
                st.error('Enter a name and choose its lookup entry.')
            else:
                try:
                    apply_alias(resolver, kind, source, target)
                    st.rerun()
                except MappingError as exc:
                    st.error(str(exc))

    st.markdown('#### Your confirmed mappings')
    saved = current_mappings()
    entries = [(kind, source, target) for kind in ['category', 'subcategory'] for source, target in saved[kind].items()]
    if entries:
        st.dataframe(pd.DataFrame([{'Field': kind, 'Your name': source, 'Lookup entry': resolver.label(kind, target),
                                    'Rule': resolver.detail(kind, target)} for kind, source, target in entries]),
                     hide_index=True, width='stretch')
        remove = st.selectbox('Mapping to remove', range(len(entries)), index=None, key='mapping_remove_choice',
                              format_func=lambda i: f'{entries[i][0]}: {entries[i][1]}')
        if st.button('Remove selected mapping', disabled=remove is None):
            kind, source, _ = entries[remove]
            del st.session_state['name_mappings'][kind][source]
            st.rerun()
    else:
        st.caption('No custom mappings yet. Standard formatting matches and known aliases work automatically.')
    st.download_button('Download my mappings JSON', json.dumps(saved, indent=2, ensure_ascii=False),
                        'asin_name_mappings.json', 'application/json', key='mapping_export')
    with st.expander('Import saved mappings'):
        uploaded = st.file_uploader('Mapping JSON file', type=['json'], key='mapping_import')
        replace = st.checkbox('Replace my current mappings', key='mapping_replace', value=False)
        if st.button('Import mappings', disabled=uploaded is None):
            try:
                value = json.loads(uploaded.getvalue().decode('utf-8-sig'))
                merged = resolver.merge(value, replace=replace)
                st.session_state['name_mappings'] = merged
                st.rerun()
            except (ValueError, TypeError, UnicodeError) as exc:
                st.error(f'Could not import mappings. Existing mappings were kept. {exc}')
