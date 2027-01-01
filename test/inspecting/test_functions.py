"""
Tests for function signature utilities.
"""

from inspect import Parameter
from typing import Any, Optional

from typecraft.inspecting.annotations import Annotation
from typecraft.inspecting.functions import ParameterInfo, SignatureInfo


def test_basic_function():
    """
    Test extracting signature from a basic function.
    """

    def func(x: int, y: str) -> bool:
        return True

    sig = SignatureInfo(func)

    assert sig.func is func
    assert isinstance(sig.return_annotation, Annotation)
    assert sig.return_annotation == Annotation(bool)
    assert len(sig.params) == 2

    # check first parameter
    assert "x" in sig.params
    param_x = sig.params["x"]
    assert isinstance(param_x, ParameterInfo)
    assert param_x.annotation == Annotation(int)
    assert param_x.parameter.name == "x"
    assert param_x.index == 0

    # check second parameter
    assert "y" in sig.params
    param_y = sig.params["y"]
    assert param_y.annotation == Annotation(str)
    assert param_y.parameter.name == "y"
    assert param_y.index == 1


def test_no_parameters():
    """
    Test function with no parameters.
    """

    def func() -> int:
        return 42

    sig = SignatureInfo(func)

    assert sig.return_annotation == Annotation(int)
    assert len(sig.params) == 0


def test_missing_annotations():
    """
    Test function with missing parameter and return annotations.
    """

    def func(x):
        return x

    sig = SignatureInfo(func)
    assert len(sig.params) == 1
    assert sig.params["x"].annotation is None
    assert sig.return_annotation is None


def test_stringized_annotations():
    """
    Test that stringized annotations are resolved.
    """

    def func(x: "int", y: "str") -> "bool":
        return True

    sig = SignatureInfo(func)

    assert sig.params["x"].annotation == Annotation(int)
    assert sig.params["y"].annotation == Annotation(str)
    assert sig.return_annotation == Annotation(bool)


def test_forward_reference_error():
    """
    Test that unresolvable forward references result in `annotation` being `None`.
    """

    def func(x: "NonexistentType") -> int:  # type: ignore # noqa: F821
        return 1

    sig = SignatureInfo(func)
    assert len(sig.params) == 1
    assert sig.params["x"].annotation is None
    assert sig.return_annotation is None


def test_lambda():
    """
    Test extracting signature from lambda.
    """

    sig = SignatureInfo(lambda x: x + 1)
    assert len(sig.params) == 1
    assert sig.params["x"].annotation is None
    assert sig.return_annotation is None


def test_variadic_args():
    """
    Test function with *args and **kwargs.
    """

    def func(x: int, *args: str, **kwargs: Any) -> bool:
        return True

    sig = SignatureInfo(func)

    assert len(sig.params) == 3
    assert sig.params["x"].annotation == Annotation(int)
    assert sig.params["args"].annotation == Annotation(str)
    assert sig.params["kwargs"].annotation == Annotation(Any)


def test_parameter_inspection():
    """
    Verify parameter inspection.
    """

    # positional-only
    def func1(x: int, y: str, /) -> bool:
        return True

    sig = SignatureInfo(func1)

    assert len(sig.params) == 2
    x, y = sig.params["x"], sig.params["y"]

    assert x.parameter.kind == Parameter.POSITIONAL_ONLY
    assert x.annotation
    assert x.annotation.raw is int
    assert x.index == 0

    assert y.parameter.kind == Parameter.POSITIONAL_ONLY
    assert y.annotation
    assert y.annotation.raw is str
    assert y.index == 1

    params = list(sig.get_params(annotation=int, positional_only=True))
    assert len(params) == 1
    x = params[0]
    assert x.annotation
    assert x.annotation.raw is int
    assert x.index == 0

    params = list(sig.get_params(annotation=str, positional_only=True))
    assert len(params) == 1
    y = params[0]
    assert y.annotation
    assert y.annotation.raw is str
    assert y.index == 1

    def func2(x: int, *, y: str, z: bool) -> None:
        pass

    # keyword-only
    sig = SignatureInfo(func2)

    assert len(sig.params) == 3
    x, y, z = sig.params["x"], sig.params["y"], sig.params["z"]
    assert x.parameter.kind == Parameter.POSITIONAL_OR_KEYWORD
    assert y.parameter.kind == Parameter.KEYWORD_ONLY
    assert z.parameter.kind == Parameter.KEYWORD_ONLY

    params = list(sig.get_params(keyword_only=True))
    assert len(params) == 2
    x, y = params
    assert x is sig.params["y"]
    assert y is sig.params["z"]

    # default values
    def func3(x: int, y: str = "default", z: Optional[bool] = None) -> int:
        return x

    sig = SignatureInfo(func3)

    assert len(sig.params) == 3
    x, y, z = sig.params["x"], sig.params["y"], sig.params["z"]
    assert x.parameter.default == Parameter.empty
    assert y.parameter.default == "default"
    assert z.parameter.default is None

    # Any parameter
    def func4(x: Any, y: str) -> tuple[Any, str]:
        return (x, y)

    sig = SignatureInfo(func4)

    # specific annotation should not match Any
    params = list(sig.get_params(annotation=str))
    assert len(params) == 1
    y = params[0]
    assert y.annotation
    assert y.annotation.raw is str
    assert y.index == 1


def test_bound_method():
    """
    Test extracting signature from a bound method.
    """

    class MyClass:
        def method(self, x: int, y: str) -> bool:
            return True

    obj = MyClass()
    sig = SignatureInfo(obj.method)

    # bound method should not include 'self'
    assert len(sig.params) == 2
    assert sig.params["x"].annotation == Annotation(int)
    assert sig.params["y"].annotation == Annotation(str)
    assert "self" not in sig.params


def test_class_method():
    """
    Test extracting signature from a classmethod.
    """

    class MyClass:
        @classmethod
        def method(cls, x: int, y: str) -> bool:
            return True

    sig = SignatureInfo(MyClass.method)

    # classmethod should not include 'cls'
    assert len(sig.params) == 2
    assert sig.params["x"].annotation == Annotation(int)
    assert sig.params["y"].annotation == Annotation(str)
    assert "cls" not in sig.params


def test_static_method():
    """
    Test extracting signature from a static method.
    """

    class MyClass:
        @staticmethod
        def method(x: int, y: str) -> bool:
            return True

    sig = SignatureInfo(MyClass.method)

    assert len(sig.params) == 2
    assert sig.params["x"].annotation == Annotation(int)
    assert sig.params["y"].annotation == Annotation(str)


def test_get_params():
    """
    Test getting parameters by name and filtering them by kind.
    """

    def func(a: int, /, b: int, *args: int, c: int, **kwargs: int):
        pass

    sig = SignatureInfo(func)

    def get_names(**kinds: bool) -> list[str]:
        return [p.parameter.name for p in sig.get_params(**kinds)]

    assert sig.get_param("b") is sig.params["b"]
    assert sig.get_param("d") is None

    assert get_names() == ["a", "b", "args", "c", "kwargs"]
    assert get_names(positional=True) == ["a", "b"]
    assert get_names(keyword=True) == ["b", "c"]
    assert get_names(positional_only=True) == ["a"]
    assert get_names(positional_or_keyword=True) == ["b"]
    assert get_names(keyword_only=True) == ["c"]
    assert get_names(var_positional=True) == ["args"]
    assert get_names(var_keyword=True) == ["kwargs"]


def test_get_params_unannotated():
    """
    Test that parameters without an annotation don't match an annotation filter.
    """

    def func(a, b: int):
        pass

    params = SignatureInfo(func).get_params(annotation=int)
    assert [p.parameter.name for p in params] == ["b"]


def test_repr():
    """
    Test string representation.
    """

    def func(a: int) -> str:
        return str(a)

    sig = SignatureInfo(func)
    assert repr(sig) == f"func({sig.params}) -> {Annotation(str)}"
