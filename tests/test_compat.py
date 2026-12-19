"""The hard rule "standard library only, Python 3.8+", checked on any Python.

CI also runs the whole suite on 3.8. This catches the usual slips locally first:
syntax newer than 3.8, and the newer typing forms and str methods that parse fine
but fail at run time on 3.8.
"""
import ast
import os
import unittest

from fakesys import HERE

SRC = os.path.join(os.path.dirname(HERE), 'src', 'lmon')
NEW_METHODS = {'removeprefix', 'removesuffix'}                  # 3.9
GENERIC_BUILTINS = {'list', 'dict', 'tuple', 'set', 'frozenset', 'type'}   # list[int]: 3.9


def sources():
    for n in sorted(os.listdir(SRC)):
        if n.endswith('.py'):
            path = os.path.join(SRC, n)
            with open(path, encoding='utf-8') as f:
                yield n, f.read()


def annotations(tree):
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args = node.args
            for a in args.posonlyargs + args.args + args.kwonlyargs + [args.vararg, args.kwarg]:
                if a is not None and a.annotation is not None:
                    yield a.annotation
            if node.returns is not None:
                yield node.returns
        elif isinstance(node, ast.AnnAssign):
            yield node.annotation


class Py38Test(unittest.TestCase):
    def test_syntax_parses_as_python_3_8(self):
        for name, text in sources():
            try:
                ast.parse(text, name, feature_version=(3, 8))
            except ValueError:
                self.skipTest('this Python no longer parses as 3.8')
            except SyntaxError as e:
                self.fail('%s:%s needs Python newer than 3.8: %s' % (name, e.lineno, e.msg))

    def test_no_newer_runtime_features(self):
        for name, text in sources():
            tree = ast.parse(text, name)
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) and node.attr in NEW_METHODS:
                    self.fail('%s:%d uses .%s (Python 3.9)' % (name, node.lineno, node.attr))
            for ann in annotations(tree):
                for node in ast.walk(ann):
                    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
                        self.fail('%s:%d uses an X | Y annotation (3.10)' % (name, node.lineno))
                    if (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name)
                            and node.value.id in GENERIC_BUILTINS):
                        self.fail('%s:%d uses %s[...] (3.9)' % (name, node.lineno, node.value.id))


if __name__ == '__main__':
    unittest.main()
