"""Vzorec, dosazení a hodnota jsou jeden zápis."""
import math

import pytest

from stabilizer.calc import expr
from stabilizer.calc.sheet import Sheet
from stabilizer.i18n import N_

FORMULA = "k*pi**2*E/(12*(1 - nu**2))*(t/b)**2"


def test_value_symbols_and_numbers():
    v = dict(k=4, E=72000.0, nu=0.33, t=1.5, b=100.0)
    assert expr.evaluate(FORMULA, v) == pytest.approx(4 * math.pi ** 2 * 72000 / 12 / (1 - .33 ** 2) * .015 ** 2)
    assert expr.symbolic(FORMULA) == "k · π² · E / (12 · (1 − ν²)) · (t / b)²"
    assert expr.substituted(FORMULA, v) == "4 · π² · 72000 / (12 · (1 − 0.33²)) · (1.5 / 100)²"
    assert expr.symbolic("F_c_el/2", rich=True) == "<i>F</i><sub>c,el</sub> / 2"
    assert expr.excel("sqrt(a_1)*pi/-2", {"a_1": "B4"}) == "=((SQRT(B4)*PI())/(-2))"
    assert expr.names(FORMULA) == ["k", "E", "nu", "t", "b"]


@pytest.mark.parametrize(("formula", "text"), [
    ("a - (b - c)", "a − (b − c)"), ("a/(b*c)", "a / (b · c)"), ("(a + b)*c", "(a + b) · c"), ("(a/b)**2", "(a / b)²"),
    ("a**(n - 1)", "a^(n − 1)"), ("(a**2)**3", "(a²)³"), ("-a*b", "−a · b"), ("a*(-b)", "a · (−b)"), ("a/(b/c)", "a / (b / c)")])
def test_brackets_keep_the_meaning(formula, text):
    assert expr.symbolic(formula) == text


def test_negative_numbers_are_bracketed():
    assert expr.substituted("a - b", {"a": 1, "b": -2}) == "1 − (−2)" and expr.substituted("a**2", {"a": -3}) == "(−3)²"


@pytest.mark.parametrize(("value", "text"), [(59476.3, "59476"), (0.00012346, "0.0001235"), (1.2e-7, "1.2·10⁻⁷"), (3.0, "3"), (0, "0"),
                                             (2.5e9, "2.5·10⁹"), (-12.34, "−12.34")])
def test_numbers(value, text):
    assert expr.number(value) == text


def test_sheet_returns_what_it_writes():
    s = Sheet()
    s.given("a", 3, "mm", N_("a"))
    assert s.calc("c", "a**2/2", "mm²", N_("c")) == 4.5 == s.values["c"] == s.steps[-1].value
    assert s.steps[-1].substituted() == "3² / 2"
    with pytest.raises(KeyError):
        s.calc("d", "missing*2", "", N_("d"))
