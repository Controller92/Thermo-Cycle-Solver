# Simple test runner for the project - runs TestShell tests
import importlib
import TestShell as ts
importlib.reload(ts)

if __name__ == '__main__':
    passed = True
    for name in dir(ts):
        if name.startswith('test_'):
            fn = getattr(ts, name)
            print('Running', name)
            try:
                fn()
            except Exception as e:
                passed = False
                print('FAILED', name, e)
    if passed:
        print('All tests passed')
    else:
        print('Some tests failed')
