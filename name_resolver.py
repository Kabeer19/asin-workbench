"""Shared, auditable name matching. Similarity only suggests; it never sets a rate."""
from collections import defaultdict
from dataclasses import dataclass
from difflib import get_close_matches
import json
import re
import unicodedata


class MappingError(ValueError):
    pass


MISSING_LABELS = {'', '0', 'n a', 'na', 'nan', 'none', 'null'}


def normalize_name(value):
    text = '' if value is None else str(value)
    text = re.sub(r'([a-z])([A-Z])', r'\1 \2', text)
    text = unicodedata.normalize('NFKD', text)
    text = ''.join(c for c in text if not unicodedata.combining(c) and unicodedata.category(c) != 'Cf')
    text = text.casefold().replace('&', ' and ')
    text = re.sub(r"['’]", '', text)
    return ' '.join(re.findall(r'[^\W_]+', text, flags=re.UNICODE))


def singular_name(value):
    def singular(token):
        if len(token) > 4 and token.endswith('ies'):
            return token[:-3] + 'y'
        if len(token) > 3 and token.endswith('s') and not token.endswith(('ss', 'us', 'is')):
            return token[:-1]
        return token
    return ' '.join(singular(t) for t in normalize_name(value).split())


def empty_mappings():
    return {'version': 1, 'category': {}, 'subcategory': {}}


@dataclass(frozen=True)
class Match:
    target: str | None
    method: str
    suggestions: tuple = ()


class NameResolver:
    def __init__(self, referral, duty, mappings=None):
        self.referral, self.duty = referral, duty
        self.tables = {'category': referral['category_mappings'], 'subcategory': duty['subcategories']}
        self.normalized = {}
        self.singular = {}
        self.cache = {}
        for kind, table in self.tables.items():
            normal, singular = defaultdict(list), defaultdict(list)
            for target in table:
                if normalize_name(target) in MISSING_LABELS:
                    continue
                names = [target]
                if kind == 'subcategory':
                    names.append(table[target].get('label', target))
                else:
                    names.append(table[target]['amazon_category'])
                for name in names:
                    for index, value in [(normal, normalize_name(name)), (singular, singular_name(name))]:
                        if target not in index[value]:
                            index[value].append(target)
            self.normalized[kind] = dict(normal)
            self.singular[kind] = dict(singular)
        self.defaults = {'category': {
            normalize_name('Health, Household & Personal Care'): 'health & personal care',
            normalize_name('Kitchen & Dining'): 'kitchen',
        }, 'subcategory': {}}
        self.mappings = self.validate(mappings or empty_mappings())
        self.custom = {kind: {normalize_name(source): target for source, target in self.mappings[kind].items()}
                       for kind in self.tables}

    def signature(self, kind, target):
        record = self.tables[kind][target]
        if kind == 'subcategory':
            return record['duty_percent']
        return record['amazon_category']

    def label(self, kind, target):
        if kind == 'subcategory':
            return self.duty['subcategories'][target].get('label', target)
        return target.upper() if target in ('pc', 'biss') else target.title()

    def detail(self, kind, target):
        if kind == 'subcategory':
            entry = self.duty['subcategories'][target]
            extra = ' · conflicting later rows; first rate retained' if entry.get('conflicting_rates') else ''
            return f'{entry["duty_percent"]:g}% duty · first source row {entry["first_source_row"]}{extra}'
        entry = self.referral['category_mappings'][target]
        return f'{entry["amazon_category"]} · {entry["source_rule"]}'

    def options(self, kind):
        return sorted(k for k in self.tables[kind] if normalize_name(k) not in MISSING_LABELS)

    def validate(self, mappings):
        if not isinstance(mappings, dict) or mappings.get('version', 1) != 1:
            raise MappingError('Mapping file must be a version 1 JSON object.')
        if set(mappings) - {'version', 'category', 'subcategory'}:
            raise MappingError('Mapping file has unrecognised fields; expected category and subcategory.')
        result = empty_mappings()
        for kind in self.tables:
            values = mappings.get(kind, {})
            if not isinstance(values, dict):
                raise MappingError(f'{kind} mappings must be a JSON object of input name → lookup key.')
            normalized = {}
            for source, target in values.items():
                if not isinstance(source, str) or not isinstance(target, str):
                    raise MappingError('Mapping names and lookup keys must be text.')
                n = normalize_name(source)
                if n in MISSING_LABELS:
                    raise MappingError('Blank names and missing-value placeholders cannot be mapped.')
                if target not in self.tables[kind] or target not in self.options(kind):
                    raise MappingError(f'Unknown {kind} lookup key: {target}')
                raw = source.strip().casefold()
                if raw in self.tables[kind] and raw != target:
                    raise MappingError(f'Cannot replace the existing lookup entry {source}. Map an alternative name instead.')
                existing = self.normalized[kind].get(n, [])
                if existing and target not in existing:
                    raise MappingError(f'{source} already identifies a different existing entry. Choose an unknown name.')
                if n in normalized and normalized[n] != target:
                    raise MappingError(f'Conflicting mappings for formatting variants of {source}.')
                normalized[n] = target
                result[kind][source.strip()] = target
        return result

    def resolve(self, kind, value):
        raw = '' if value is None else str(value).strip()
        cache_key = (kind, raw)
        if cache_key in self.cache:
            return self.cache[cache_key]
        n = normalize_name(raw)
        target = raw.casefold()
        if n in MISSING_LABELS:
            answer = Match(None, 'Missing')
        elif target in self.tables[kind]:
            answer = Match(target, 'Exact')
        elif n in self.custom[kind]:
            answer = Match(self.custom[kind][n], 'Your mapping')
        elif n in self.defaults[kind] and self.defaults[kind][n] in self.tables[kind]:
            answer = Match(self.defaults[kind][n], 'Known alias')
        else:
            candidates = self.normalized[kind].get(n, [])
            method = 'Formatting'
            if not candidates:
                candidates = self.singular[kind].get(singular_name(raw), [])
                method = 'Singular/plural'
            if candidates and len({self.signature(kind, c) for c in candidates}) == 1:
                answer = Match(candidates[0], method)
            elif candidates:
                answer = Match(None, 'Ambiguous', tuple(candidates))
            else:
                suggested = []
                for candidate in get_close_matches(n, list(self.normalized[kind]), n=5, cutoff=.4):
                    for t in self.normalized[kind][candidate]:
                        if t not in suggested:
                            suggested.append(t)
                answer = Match(None, 'Needs mapping', tuple(suggested[:5]))
        self.cache[cache_key] = answer
        return answer

    def merge(self, added, replace=False):
        added = self.validate(added)
        merged = empty_mappings() if replace else json.loads(json.dumps(self.mappings))
        for kind in self.tables:
            for source, target in added[kind].items():
                for old in list(merged[kind]):
                    if normalize_name(old) == normalize_name(source):
                        del merged[kind][old]
                merged[kind][source] = target
        return self.validate(merged)


def unresolved_names(resolver, records):
    combined = {}
    for record in records:
        kind, raw = record['kind'], record['name']
        match = resolver.resolve(kind, raw)
        if match.target is not None:
            continue
        k = (kind, str(raw).strip())
        row = combined.setdefault(k, {'kind': kind, 'name': str(raw).strip(), 'count': 0, 'match': match})
        row['count'] += record.get('count', 1)
    return list(combined.values())


def research_name_records(frame):
    records = []
    for kind, column in [('category', 'Category'), ('subcategory', 'Sub-category')]:
        for name, count in frame[column].value_counts(dropna=False).items():
            records.append({'kind': kind, 'name': str(name), 'count': int(count)})
    return records
