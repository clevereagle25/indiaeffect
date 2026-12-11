"""Catch eager-annotation failures even when tests run on a deferred runtime."""
import ast
import importlib
import inspect
from typing import get_type_hints

from indiaeffect.paths import PROJECT_ROOT


def python_files():
    return sorted([*(PROJECT_ROOT/'src/indiaeffect').rglob('*.py'),
                   *(PROJECT_ROOT/'tests').rglob('*.py')])


def test_source_and_tests_use_python311_compatible_grammar():
    for path in python_files():
        ast.parse(path.read_text(),filename=str(path),feature_version=(3,11))


def test_all_module_annotations_resolve(monkeypatch):
    # Include test helpers/functions as well as production modules. Importing
    # modules does not execute tests or provider/database calls.
    monkeypatch.syspath_prepend(str(PROJECT_ROOT/'tests'))
    for path in python_files():
        if 'src' in path.relative_to(PROJECT_ROOT).parts[:1]:
            relative=path.relative_to(PROJECT_ROOT/'src').with_suffix('')
            name='.'.join(relative.parts)
            if name.endswith('.__init__'):name=name[:-9]
        else:
            name=path.stem
        module=importlib.import_module(name)
        get_type_hints(module)
        for value in vars(module).values():
            target=inspect.unwrap(value) if callable(value) else value
            if getattr(target,'__module__',None)!=module.__name__:
                continue
            if inspect.isfunction(target) or inspect.isclass(target):
                get_type_hints(target)
            if inspect.isclass(target):
                for member in vars(target).values():
                    if isinstance(member,(staticmethod,classmethod)):
                        member=member.__func__
                    if inspect.isfunction(member) and member.__module__==module.__name__:
                        get_type_hints(member)
