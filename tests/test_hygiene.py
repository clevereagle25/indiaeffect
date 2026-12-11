"""Receipt locations and manual least-privilege template safety contracts."""
import json
import re
from pathlib import Path

from indiaeffect.paths import PROJECT_ROOT
from indiaeffect.schema import ANALYTICS_VIEWS


def test_receipts_are_grouped_and_valid_json():
    assert not list((PROJECT_ROOT/'docs').glob('*_verification.json'))
    receipts=list((PROJECT_ROOT/'docs/verification').glob('*_verification.json'))
    expected={'deployment_verification.json','fred_api_verification.json','live_pipeline_verification.json',
              'live_dashboard_verification.json','live_analytics_verification.json'}
    assert expected <= {path.name for path in receipts}
    for path in receipts:assert isinstance(json.loads(path.read_text()),dict)


def test_document_receipt_links_resolve_after_move():
    paths=[PROJECT_ROOT/'README.md',*(PROJECT_ROOT/'docs').rglob('*.md')]
    for path in paths:
        for link in re.findall(r'\]\(([^)]+_verification\.json)\)',path.read_text()):
            assert (path.parent/link).is_file(),(path,link)
        assert not re.search(r'docs/(?!verification/)[\w]+_verification\.json',path.read_text())


def test_role_template_grants_select_to_exactly_the_five_views():
    source=(PROJECT_ROOT/'sql/04_readonly_role.sql').read_text()
    sql=re.sub(r'--[^\n]*','',source)
    grant=re.search(r'GRANT SELECT ON TABLE\s+(.*?)\s+TO indiaeffect_dashboard;',sql,re.S)
    assert grant
    granted=[name.strip() for name in grant.group(1).split(',')]
    assert granted==['public.'+name for name in ANALYTICS_VIEWS]
    assert 'GRANT SELECT ON ALL' not in sql
    assert 'ALTER DEFAULT PRIVILEGES' not in sql
    assert 'WITH GRANT OPTION' not in sql
    role=re.search(r'CREATE ROLE indiaeffect_dashboard(.*?);',sql,re.S).group(1)
    for option in ('LOGIN','NOSUPERUSER','NOCREATEDB','NOCREATEROLE','NOINHERIT','NOREPLICATION','NOBYPASSRLS'):
        assert option in role
    assert 'PASSWORD' not in role
    assert re.search(r'BEGIN;.*CREATE ROLE.*COMMIT;',sql,re.S)


def test_role_template_audits_effective_inherited_access():
    source=(PROJECT_ROOT/'sql/04_readonly_role.sql').read_text()
    for audit in ('has_database_privilege','has_schema_privilege','has_table_privilege',
                  'has_any_column_privilege','has_sequence_privilege','has_function_privilege',
                  'security_invoker=true','170000','MAINTAIN','RAISE EXCEPTION'):
        assert audit in source
    # Shared PUBLIC privileges require manual review; the template never revokes
    # privileges from existing users/apps in order to make its audit pass.
    sql=re.sub(r'--[^\n]*','',source)
    assert not re.search(r'\bREVOKE\b',sql)
