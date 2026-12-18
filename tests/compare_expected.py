#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""JSON 深度比对工具（数值容差比较），供测试与手工核对复用。

CLI: python3 tests/compare_expected.py <actual.json> <expected.json> [--tol 1e-6]
"""
import argparse
import json
import sys


def deep_diff(a, b, path='', tol=1e-6, diffs=None):
    if diffs is None:
        diffs = []
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) - set(b)):
            diffs.append(f'{path}.{k}: 仅实际输出存在')
        for k in sorted(set(b) - set(a)):
            diffs.append(f'{path}.{k}: 仅期望输出存在')
        for k in sorted(set(a) & set(b)):
            deep_diff(a[k], b[k], f'{path}.{k}', tol, diffs)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            diffs.append(f'{path}: 长度 {len(a)} vs {len(b)}')
        for i, (x, y) in enumerate(zip(a, b)):
            deep_diff(x, y, f'{path}[{i}]', tol, diffs)
    elif isinstance(a, bool) or isinstance(b, bool):
        if a is not b:
            diffs.append(f'{path}: {a!r} vs {b!r}')
    elif isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if abs(a - b) > tol:
            diffs.append(f'{path}: {a} vs {b}')
    else:
        if a != b:
            diffs.append(f'{path}: {a!r} vs {b!r}')
    return diffs


def assert_match(actual, expected, tol=1e-6, what=''):
    diffs = deep_diff(actual, expected, tol=tol)
    if diffs:
        head = '\n  '.join(diffs[:12])
        raise AssertionError(f'{what} 与期望存在 {len(diffs)} 处差异:\n  {head}')


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('actual')
    ap.add_argument('expected')
    ap.add_argument('--tol', type=float, default=1e-6)
    args = ap.parse_args()
    with open(args.actual, encoding='utf-8') as f:
        actual = json.load(f)
    with open(args.expected, encoding='utf-8') as f:
        expected = json.load(f)
    diffs = deep_diff(actual, expected, tol=args.tol)
    if diffs:
        print(f'FAIL: {len(diffs)} 处差异')
        for d in diffs[:20]:
            print('  ' + d)
        sys.exit(1)
    print(f'OK: {args.actual} 与 {args.expected} 一致')
