"""Vzorec jako jediný zápis: počítá se z něj hodnota a kreslí se z něj symboly, dosazení i vzorec pro Excel.

Zápis je v syntaxi Pythonu, například ``k*pi**2*E/(12*(1 - nu**2))*(t/b)**2``.
"""
from __future__ import annotations

import ast
import math
from collections.abc import Callable, Mapping
from functools import cache
from html import escape

GREEK = {"alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "eps": "ε", "eta": "η", "lam": "λ", "mu": "μ", "nu": "ν", "pi": "π",
         "rho": "ρ", "sigma": "σ", "tau": "τ", "phi": "φ", "psi": "ψ", "kappa": "κ", "omega": "ω"}
FUNCTIONS = {"sqrt": math.sqrt, "min": min, "max": max, "abs": abs, "exp": math.exp, "tanh": math.tanh,
             "log10": math.log10}
_RAISED = str.maketrans("0123456789-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻")
_RANK = {ast.Add: 1, ast.Sub: 1, ast.Mult: 2, ast.Div: 2, ast.USub: 3, ast.Pow: 4}


@cache
def parse(formula: str) -> ast.expr:
    return ast.parse(formula, mode="eval").body


def names(formula: str) -> list[str]:
    """Veličiny vzorce v pořadí, jak jdou za sebou."""
    calls = {id(n.func) for n in ast.walk(parse(formula)) if isinstance(n, ast.Call)}
    found = [n for n in ast.walk(parse(formula)) if isinstance(n, ast.Name) and id(n) not in calls and n.id != "pi"]
    return list(dict.fromkeys(n.id for n in sorted(found, key=lambda n: n.col_offset)))


def evaluate(formula: str, values: Mapping[str, float]) -> float:
    def go(node: ast.expr) -> float:
        match node:
            case ast.Constant(value=v):
                return v
            case ast.Name(id=name):
                return math.pi if name == "pi" else values[name]
            case ast.UnaryOp(op=ast.USub(), operand=x):
                return -go(x)
            case ast.BinOp(left=a, op=op, right=b):
                x, y = go(a), go(b)
                match op:
                    case ast.Add():
                        return x + y
                    case ast.Sub():
                        return x - y
                    case ast.Mult():
                        return x * y
                    case ast.Div():
                        return x / y
                    case ast.Pow():
                        return x ** y
            case ast.Call(func=ast.Name(id=name), args=args):
                return FUNCTIONS[name](*map(go, args))
        raise ValueError(formula)
    return float(go(parse(formula)))


def symbol(name: str, rich: bool = False) -> str:
    """``F_c_el`` → F s indexem „c,el“; řecká písmena podle názvu."""
    head, _, low = name.partition("_")
    head = GREEK.get(head, head)
    low = ",".join(GREEK.get(p, p) for p in low.split("_")) if low else ""
    if rich:
        return f"<i>{escape(head)}</i><sub>{escape(low)}</sub>" if low else f"<i>{escape(head)}</i>"
    return f"{head}_{low}" if low else head


def number(value: float, digits: int = 4) -> str:
    """Číslo do vzorce na platné číslice, bez exponentu v běžném rozsahu."""
    if value == 0:
        return "0"
    if math.isinf(value):
        return "∞" if value > 0 else "−∞"
    size = math.floor(math.log10(abs(value)))
    if -4 <= size < 7:
        text = f"{value:.{max(digits - 1 - size, 0)}f}"
        text = text.rstrip("0").rstrip(".") if "." in text else text
    else:
        text = f"{value:.{digits - 1}e}"
        base, power = text.split("e")
        text = f"{base.rstrip('0').rstrip('.')}·10{str(int(power)).translate(_RAISED)}"
    return text.replace("-", "−")


def render(formula: str, name: Callable[[str], str], rich: bool = False) -> str:
    """Vzorec jako text; ``name`` dodá symbol nebo číslo místo veličiny."""
    def wrap(text: str, inner: int, outer: int) -> str:
        return f"({text})" if inner < outer else text

    def go(node: ast.expr) -> tuple[str, int]:
        match node:
            case ast.Constant(value=v):
                return f"{v:g}", 9
            case ast.Name(id=key):
                if key == "pi":
                    return "π", 9
                text = name(key)
                return (text, 3) if text.startswith("−") else (text, 2 if "·10" in text else 9)
            case ast.UnaryOp(operand=x):
                text, rank = go(x)
                return "−" + wrap(text, rank, 2), 3
            case ast.BinOp(left=a, op=op, right=b):
                rank = _RANK[type(op)]
                (x, rx), (y, ry) = go(a), go(b)
                if isinstance(op, ast.Pow):
                    x = wrap(x, rx, 6)
                    if isinstance(b, ast.Constant) and isinstance(b.value, int):
                        return x + (f"<sup>{y}</sup>" if rich else y.translate(_RAISED)), 5
                    return x + (f"<sup>{y}</sup>" if rich else f"^({y})"), 5
                strict = rank + 1 if isinstance(op, ast.Sub | ast.Div) else rank
                y = f"({y})" if y.startswith("−") else wrap(y, ry, strict)
                sign = {ast.Add: " + ", ast.Sub: " − ", ast.Mult: " · ", ast.Div: " / "}[type(op)]
                return wrap(x, rx, rank) + sign + y, rank
            case ast.Call(func=ast.Name(id=key), args=args):
                inside = [go(x)[0] for x in args]
                if key == "sqrt":
                    return f"√({inside[0]})", 9
                if key == "abs":
                    return f"|{inside[0]}|", 9
                return f"{key}({'; '.join(inside)})", 9
        raise ValueError(formula)
    return go(parse(formula))[0]


def symbolic(formula: str, rich: bool = False) -> str:
    return render(formula, lambda n: symbol(n, rich), rich)


def substituted(formula: str, values: Mapping[str, float], rich: bool = False) -> str:
    return render(formula, lambda n: number(values[n]), rich)


def excel(formula: str, cells: Mapping[str, str]) -> str:
    """Vzorec s odkazy na buňky. Závorky jsou všude, Excel má u unárního minus jinou přednost."""
    def go(node: ast.expr) -> str:
        match node:
            case ast.Constant(value=v):
                return repr(v)
            case ast.Name(id=key):
                return "PI()" if key == "pi" else cells[key]
            case ast.UnaryOp(operand=x):
                return f"(-{go(x)})"
            case ast.BinOp(left=a, op=op, right=b):
                sign = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/", ast.Pow: "^"}[type(op)]
                return f"({go(a)}{sign}{go(b)})"
            case ast.Call(func=ast.Name(id=key), args=args):
                return f"{key.upper()}({','.join(map(go, args))})"
        raise ValueError(formula)
    return "=" + go(parse(formula))
