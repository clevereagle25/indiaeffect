"""Deployment entrypoint, resource discovery and workflow security contracts."""
from pathlib import Path
import yaml
import pytest
from indiaeffect.paths import PROJECT_ROOT,repository_root


def checkout(path):
    (path/"sql").mkdir(parents=True)
    (path/"sql/01_schema.sql").write_text("SELECT 1;")
    (path/"pyproject.toml").write_text("[project]\nname='indiaeffect'\n")


def test_source_checkout_resource_discovery(tmp_path):
    checkout(tmp_path)
    source=tmp_path/"src/indiaeffect/paths.py"
    assert repository_root(source,tmp_path/"elsewhere")==tmp_path


def test_regular_install_uses_checkout_not_site_packages(tmp_path):
    repo=tmp_path/"repo";repo.mkdir();checkout(repo)
    installed=tmp_path/"venv/lib/python3.14/site-packages/indiaeffect/paths.py"
    assert repository_root(installed,repo)==repo
    assert repository_root(installed,tmp_path)==tmp_path


def test_cloud_entrypoint_and_noneditable_requirements():
    assert (PROJECT_ROOT/"src/indiaeffect/dashboard.py").is_file()
    lines=[line.strip() for line in (PROJECT_ROOT/"requirements.txt").read_text().splitlines() if line.strip() and not line.startswith('#')]
    assert lines==['.']


def test_scheduled_workflow_secret_and_failure_contracts():
    # BaseLoader treats YAML's `on` literally and avoids YAML 1.1 boolean surprises.
    document=yaml.load((PROJECT_ROOT/".github/workflows/pipeline.yml").read_text(),Loader=yaml.BaseLoader)
    assert document['on']['schedule']==[{'cron':'0 2 */5 * *'}]
    assert 'workflow_dispatch' in document['on']
    assert document['permissions']=={'contents':'read'}
    assert document['concurrency']['cancel-in-progress']=='false'
    steps=document['jobs']['ingest']['steps']
    secured=[step for step in steps if 'DATABASE_URL' in step.get('env',{})]
    assert len(secured)==3
    for step in secured:
        assert step['env']['DATABASE_URL']=='${{ secrets.DATABASE_URL }}'
        assert 'exit 1' in step['run'] and '::error::' in step['run']
        assert 'set -x' not in step['run'] and 'printenv' not in step['run']
        assert not any(('$DATABASE_URL' in line or '${DATABASE_URL' in line) for line in step['run'].splitlines() if line.strip().startswith('echo'))
    commands='\n'.join(step.get('run','') for step in steps)
    assert commands.index('pip install') < commands.index('scripts/apply_schema.py') < commands.index('scripts/run_pipeline.py')


@pytest.mark.parametrize('filename',['ci.yml','pipeline.yml'])
def test_workflow_yaml_is_a_mapping_with_jobs(filename):
    result=yaml.load((PROJECT_ROOT/'.github/workflows'/filename).read_text(),Loader=yaml.BaseLoader)
    assert isinstance(result,dict) and result['jobs'] and result['on']


def test_fred_secret_is_scoped_to_pipeline_step_and_actions_use_node24_releases():
    workflow=yaml.load((PROJECT_ROOT/'.github/workflows/pipeline.yml').read_text(),Loader=yaml.BaseLoader)
    assert 'FRED_API_KEY' not in workflow.get('env',{})
    for job in workflow['jobs'].values():
        assert 'FRED_API_KEY' not in job.get('env',{})
        scoped=[step for step in job['steps'] if 'FRED_API_KEY' in step.get('env',{})]
        assert len(scoped)==1
        assert scoped[0]['env']['FRED_API_KEY']=='${{ secrets.FRED_API_KEY }}'
        assert 'python scripts/run_pipeline.py' in scoped[0]['run']
    for filename in ('ci.yml','pipeline.yml'):
        content=(PROJECT_ROOT/'.github/workflows'/filename).read_text()
        assert 'actions/checkout@v7.0.1' in content
        assert 'actions/setup-python@v7.1.0' in content
