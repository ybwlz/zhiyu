# -*- coding: utf-8 -*-
"""公式定界规范化（2026-12-30）：OCR/抽取文本里的 LaTeX 源码不许
漏进正文当普通字显示（yao 真机：《雅可比换元》OCR 版正文里
\\to、\\sin 原样露出）。

渲染端（App doc_markdown / 网页 MathJax）只认 $...$ 与 $$...$$，
所以进正文/搜索层之前统一：
- \\[...\\] -> $$...$$，\\(...\\) -> $...$；
- 裸命令（\\sin、\\to、\\frac{a}{b}、\\alpha 等，已知数学命令表）
  连同花括号参数与上下标一起包进 $...$；
- 代码围栏/行内代码、已在 $...$ / $$...$$ 里的内容不动；
- 未知反斜杠命令（如 \\n、路径）不碰，不误伤普通文本。
"""
import re

# 已知数学命令（函数/希腊字母/运算符/关系符）。只包这些，
# 避免把普通文本里的反斜杠词误判成公式。
_MATH_COMMANDS = {
    'sin', 'cos', 'tan', 'cot', 'sec', 'csc', 'arcsin', 'arccos',
    'arctan', 'sinh', 'cosh', 'tanh', 'log', 'ln', 'lg', 'exp',
    'lim', 'max', 'min', 'sup', 'inf', 'det', 'dim', 'ker', 'deg',
    'gcd', 'arg', 'mod', 'to', 'gets', 'mapsto', 'rightarrow',
    'leftarrow', 'leftrightarrow', 'Rightarrow', 'Leftarrow',
    'Leftrightarrow', 'longrightarrow', 'longleftarrow', 'implies',
    'iff', 'infty', 'partial', 'nabla', 'forall', 'exists',
    'emptyset', 'varnothing', 'in', 'notin', 'subset', 'supset',
    'subseteq', 'supseteq', 'cup', 'cap', 'setminus', 'times',
    'cdot', 'cdots', 'ldots', 'dots', 'vdots', 'ddots', 'pm', 'mp',
    'div', 'ast', 'star', 'circ', 'bullet', 'oplus', 'otimes',
    'leq', 'geq', 'neq', 'ne', 'approx', 'equiv', 'sim', 'simeq',
    'cong', 'propto', 'll', 'gg', 'perp', 'parallel', 'angle',
    'triangle', 'square', 'sum', 'prod', 'int', 'iint', 'iiint',
    'oint', 'bigcup', 'bigcap', 'frac', 'dfrac', 'tfrac', 'sqrt',
    'binom', 'overline', 'underline', 'hat', 'bar', 'vec', 'dot',
    'ddot', 'tilde', 'widehat', 'widetilde', 'mathbf', 'mathrm',
    'mathit', 'mathbb', 'mathcal', 'mathfrak', 'text', 'left',
    'right', 'begin', 'end', 'quad', 'qquad', 'alpha', 'beta',
    'gamma', 'delta', 'epsilon', 'varepsilon', 'zeta', 'eta',
    'theta', 'vartheta', 'iota', 'kappa', 'lambda', 'mu', 'nu',
    'xi', 'pi', 'rho', 'sigma', 'tau', 'upsilon', 'phi', 'varphi',
    'chi', 'psi', 'omega', 'Gamma', 'Delta', 'Theta', 'Lambda',
    'Xi', 'Pi', 'Sigma', 'Upsilon', 'Phi', 'Psi', 'Omega',
    'prime', 'degree', 'circ', 'ell', 'hbar', 'imath', 'jmath',
    'Re', 'Im', 'aleph', 'wp', 'neg', 'land', 'lor', 'lnot',
    'wedge', 'vee', 'models', 'vdash', 'dashv', 'top', 'bot',
}

# 裸命令：\name 后跟可选的 {..} 参数（至多两个，frac/binom）与
# 可选上下标（^x / ^{..} / _x / _{..}，至多各一）。
_BARE_CMD_RE = re.compile(
    r'\\([a-zA-Z]+)'
    r'((?:\s*\{[^{}]*\}){0,2})'
    r'((?:\s*[\^_](?:\{[^{}]*\}|[a-zA-Z0-9])){0,2})'
)

# 保护区：代码围栏、行内代码、已有 $$...$$ / $...$
_PROTECTED_RE = re.compile(
    r'(```.*?```|~~~.*?~~~|`[^`\n]*`|\$\$.*?\$\$|\$[^$\n]+?\$)',
    re.DOTALL,
)


def _wrap_bare(segment):
    def repl(m):
        name = m.group(1)
        if name not in _MATH_COMMANDS:
            return m.group(0)
        body = '\\' + name + (m.group(2) or '') + (m.group(3) or '')
        return '$' + body.strip() + '$'
    return _BARE_CMD_RE.sub(repl, segment)


def normalize_formula_delimiters(text):
    """把 OCR/抽取文本里的公式定界统一成 $...$ / $$...$$。

    幂等：已规范的文本原样返回；代码与已有公式不动。
    """
    if not text or '\\' not in text:
        return text or ''
    # \[...\] / \(...\) 先换定界（跨行 display 也认）
    text = re.sub(r'\\\[(.+?)\\\]', r'$$\1$$', text, flags=re.DOTALL)
    text = re.sub(r'\\\((.+?)\\\)', r'$\1$', text, flags=re.DOTALL)
    parts = _PROTECTED_RE.split(text)
    for i in range(0, len(parts), 2):
        parts[i] = _wrap_bare(parts[i])
    return ''.join(parts)
