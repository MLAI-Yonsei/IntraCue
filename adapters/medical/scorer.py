import ast
from datetime import datetime
from hashlib import sha256
import math
import operator
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent / "evaluation"
PINNED = {
    "run.py": "4ec76950e0dcb931ee73c04187fc8353337260584f79951aaa1148a176940fef",
    "evaluate.py": "cd18dce64e44a80db6981f2634633adb5cdd34786ef48844e05ee7ef5042498b",
}
ANSWER = re.compile(r'[Aa]nswer":\s*(.*?)\}')
EXPLANATION = re.compile(r'"step_by_step_thinking":\s*"([^"]+)"\s*,\s*"[Aa]nswer"')
BINOPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
          ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod}
COMPARE = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt,
           ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge}
FUNCTIONS = {"min": min, "pow": pow, "round": round, "abs": abs, "int": int, "float": float}
MATH = {name: getattr(math, name) for name in
        ("sqrt", "exp", "log", "log10", "log2", "floor", "ceil", "fabs", "sin", "cos", "tan")}
NUMPY_ALIASES = {"sqrt": math.sqrt, "exp": math.exp, "log": math.log,
                 "log10": math.log10, "log2": math.log2, "absolute": abs, "abs": abs,
                 "power": pow, "round": round, "floor": math.floor, "ceil": math.ceil}


def _number(value):
    if type(value) not in (int, float) or abs(value) > 1e100 or not math.isfinite(value):
        raise ValueError("Unsupported numeric value")
    return value


def _power(base, exponent):
    if abs(exponent) > 64:
        raise ValueError("Exponent exceeds parser limit")
    return pow(base, exponent)


def _call(node, arguments):
    if node.keywords or not 1 <= len(arguments) <= 8:
        raise ValueError("Unsupported function arguments")
    if isinstance(node.func, ast.Name):
        name = node.func.id
        function = FUNCTIONS.get(name)
    elif isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
        name = node.func.attr
        namespace = node.func.value.id
        function = {"math": MATH, "np": NUMPY_ALIASES, "numpy": NUMPY_ALIASES}.get(
            namespace, {}
        ).get(name)
    else:
        function = None
    if function is None:
        raise ValueError("Unsupported numeric function")
    if function is pow:
        return _power(*arguments)
    if function is round and len(arguments) == 2 and abs(arguments[1]) > 64:
        raise ValueError("Precision exceeds parser limit")
    return function(*arguments)


def bounded_numeric(source):
    if len(source) > 4096:
        raise ValueError("Numeric expression exceeds length limit")
    tree = ast.parse(source.strip(), mode="eval")
    if sum(1 for _ in ast.walk(tree)) > 128:
        raise ValueError("Numeric expression exceeds node limit")

    def walk(node, depth=0):
        if depth > 20:
            raise ValueError("Numeric expression exceeds depth limit")

        def scalar(child):
            return _number(walk(child, depth + 1))

        if isinstance(node, ast.Constant):
            return _number(node.value)
        if isinstance(node, ast.UnaryOp) and type(node.op) in (ast.UAdd, ast.USub):
            value = scalar(node.operand)
            return value if isinstance(node.op, ast.UAdd) else -value
        if isinstance(node, ast.BinOp):
            operation = _power if isinstance(node.op, ast.Pow) else BINOPS.get(type(node.op))
            if operation is not None:
                return _number(operation(scalar(node.left), scalar(node.right)))
        if isinstance(node, ast.Tuple) and len(node.elts) == 2:
            return tuple(scalar(child) for child in node.elts)
        if isinstance(node, ast.Call):
            return _number(_call(node, [scalar(child) for child in node.args]))
        if isinstance(node, ast.IfExp) and isinstance(node.test, ast.Compare):
            condition = node.test
            if len(condition.ops) == 1 and type(condition.ops[0]) in COMPARE:
                compare = COMPARE[type(condition.ops[0])]
                predicate = compare(scalar(condition.left), scalar(condition.comparators[0]))
                return scalar(node.body if predicate else node.orelse)
        raise ValueError("Unsupported numeric syntax")

    return walk(tree.body)


class _BoundOfficialEval(ast.NodeTransformer):
    def visit_Call(self, node):
        if isinstance(node.func, ast.Name) and node.func.id == "eval":
            replacement = ast.Call(func=ast.Name(id="bounded_numeric", ctx=ast.Load()),
                                   args=[self.visit(node.args[0])], keywords=[])
            return ast.copy_location(replacement, node)
        return self.generic_visit(node)


def _load_pinned(filename, names):
    path = ROOT / filename
    source = path.read_bytes()
    if sha256(source).hexdigest() != PINNED[filename]:
        raise RuntimeError(f"Pinned MedCalc source checksum mismatch for {filename}")
    parsed = ast.parse(source, filename=str(path))
    functions = [node for node in parsed.body
                 if isinstance(node, ast.FunctionDef) and node.name in names]
    if {function.name for function in functions} != set(names):
        raise RuntimeError(f"Missing pinned function in {filename}")
    safe_tree = _BoundOfficialEval().visit(ast.Module(body=functions, type_ignores=[]))
    globals_for_source = {"bounded_numeric": bounded_numeric, "re": re, "datetime": datetime,
                          "math": math, "np": None, "print": lambda *args: None}

    exec(compile(ast.fix_missing_locations(safe_tree), str(path), "exec"), globals_for_source)
    return globals_for_source


_RUN = _load_pinned("run.py", {"extract_answer", "zero_shot", "direct_answer"})
_EVAL = _load_pinned("evaluate.py", {"check_correctness"})


def official_messages(note: str, question: str, style: str = "zero_shot") -> list[dict]:
    if style not in {"zero_shot", "direct_answer"}:
        raise ValueError(f"Unsupported MedCalc style {style!r}")
    system, user = _RUN[style](note, question)
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def score(response_text: str, row: dict) -> dict:
    if not isinstance(response_text, str):
        raise TypeError("MedCalc response must be text")
    result = {"correct": False, "parsed_answer": None, "raw_answer": None,
              "explanation": "No Explanation", "parse_ok": False, "status": "format_error",
              "reason": None}
    if len(response_text) > 500_000:
        result["reason"] = "response_length_limit"
        return result

    raw_matches = ANSWER.findall(response_text)
    explanations = EXPLANATION.findall(response_text)
    if explanations:
        result["explanation"] = explanations[-1]
    if not raw_matches:
        result["reason"] = "official_answer_field_missing"
        return result
    result["raw_answer"] = raw_matches[-1].strip().strip('"')
    calc_id = int(row["calculator_id"])
    truth = row["ground_truth_answer"]
    lower, upper = row["lower_limit"], row["upper_limit"]
    try:
        answer, explanation = _RUN["extract_answer"](response_text, calc_id)
        result["explanation"] = explanation
        if answer == "N/A":
            result["reason"] = "official_extraction_or_numeric_guard"
            return result
        result["parsed_answer"] = answer
        correct = _EVAL["check_correctness"](answer, truth, calc_id, upper, lower)
    except (ValueError, TypeError, AttributeError, ArithmeticError, SyntaxError, UnboundLocalError):
        result["reason"] = "official_type_or_numeric_guard"
        return result

    result.update(correct=bool(correct), parse_ok=True, status="correct" if correct else "incorrect")
    return result
