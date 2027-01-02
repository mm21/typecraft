"""
Test low-level validation via `Validator` instances.
"""

from typing import Annotated, Any

from pytest import raises

from typecraft.converting.converter.type import MatchSpec
from typecraft.exceptions import ValidationError
from typecraft.inspecting.annotations import ANY, Annotation
from typecraft.lib import EmailValidator, IntValidator, StrValidator
from typecraft.validating import (
    BaseGenericTypeValidator,
    PlainValidator,
    PredicateValidator,
    TypeValidator,
    TypeValidatorRegistry,
    ValidationEngine,
    ValidationFrame,
    ValidationParams,
    validate,
)


def test_match_any():
    """
    Test conversion match to/from Any.
    """

    # can convert anything to str
    validator = TypeValidator(Any, str)

    assert validator.check_match(Annotation(int), Annotation(str))
    assert validator.check_match(ANY, Annotation(str))
    assert not validator.check_match(ANY, Annotation(int))

    # can convert str to anything
    validator = TypeValidator(str, Any)
    assert validator.check_match(Annotation(str), ANY)
    assert validator.check_match(Annotation(str), Annotation(int))
    assert validator.check_match(ANY, Annotation(str))


def test_match_widenable():
    """
    Test converter with and without widenable_target=True.
    """

    # convert to int, but not bool
    validator = TypeValidator(str, int)
    assert validator.check_match(Annotation(str), Annotation(int))
    assert not validator.check_match(Annotation(str), Annotation(bool))

    # convert to bool, but not int
    validator = TypeValidator(str, bool, match_spec=MatchSpec(widenable_target=False))
    assert validator.check_match(Annotation(str), Annotation(bool))
    assert not validator.check_match(Annotation(str), Annotation(int))

    # convert to int, or bool since it's a subtype of int
    validator = TypeValidator(
        str,
        int,
        func=lambda obj, frame: frame.target_annotation.concrete_type(obj),
        match_spec=MatchSpec(narrowable_target=True),
    )
    assert validator.check_match(Annotation(str), Annotation(int))
    assert validator.check_match(Annotation(str), Annotation(bool))


def test_match_custom():
    """
    Test conversion match to/from custom subclasses.
    """

    class CustomInt(int):
        pass

    class CustomStr(str):
        pass

    # can convert to str, but not custom str
    validator = TypeValidator(int, str)
    assert validator.check_match(Annotation(int), Annotation(str))
    assert validator.check_match(Annotation(CustomInt), Annotation(str))
    assert not validator.check_match(Annotation(int), Annotation(CustomStr))
    assert not validator.check_match(Annotation(CustomInt), Annotation(CustomStr))

    # can convert to custom str, but not str
    validator = TypeValidator(
        int, CustomStr, match_spec=MatchSpec(widenable_target=False)
    )
    assert validator.check_match(Annotation(int), Annotation(CustomStr))
    assert not validator.check_match(Annotation(int), Annotation(str))

    # can convert from custom int, but not int
    validator = TypeValidator(CustomInt, str)
    assert validator.check_match(Annotation(CustomInt), Annotation(str))
    assert not validator.check_match(Annotation(int), Annotation(str))


def test_match_union_target():
    """
    Test conversion with converter producing a union.
    """

    with raises(
        TypeError,
        match="Cannot use direct object construction when target annotation is a union",
    ):
        _ = TypeValidator(str, int | float)

    # convert based on format of input
    def convert_to_numeric(obj: str) -> int | float:
        return int(obj) if obj.isnumeric() else float(obj)

    validator = TypeValidator.from_func(convert_to_numeric)
    assert validator.check_match(Annotation(str), Annotation(int | float))
    assert validator.check_match(Annotation(str), Annotation(int | float | str))
    assert not validator.check_match(Annotation(str), Annotation(int))
    assert not validator.check_match(Annotation(str), Annotation(float))

    result = validator.convert("1", _create_frame(str, int | float))
    assert isinstance(result, int)
    assert result == 1

    result = validator.convert("1.5", _create_frame(str, int | float))
    assert isinstance(result, float)
    assert result == 1.5

    # convert based on requested type
    def convert_to_numeric_2(obj: str, frame: ValidationFrame) -> int | float:
        if frame.target_annotation.raw is int:
            return int(obj)
        else:
            assert frame.target_annotation.raw is float
            return float(obj)

    validator = TypeValidator.from_func(
        convert_to_numeric_2, match_spec=MatchSpec(narrowable_target=True)
    )
    assert validator.check_match(Annotation(str), Annotation(int))
    assert validator.check_match(Annotation(str), Annotation(float))
    assert validator.check_match(Annotation(str), Annotation(int | float))


def test_any():
    """
    Test conversion to Any.
    """

    def func1(obj: object) -> int:
        assert isinstance(obj, int)
        return -obj

    def func2(obj: object, frame: ValidationFrame) -> int:
        assert isinstance(obj, int)
        assert frame.target_annotation.concrete_type is object
        return -2 * obj

    obj = 1

    # test both function types
    validator1 = TypeValidator(Any, Any, func=func1)
    validator2 = TypeValidator(Any, Any, func=func2)

    assert validator1.can_convert(obj, ANY, ANY)
    conv_obj = validator1.convert(obj, _create_frame(Any, Any))
    assert conv_obj == -1

    assert validator2.can_convert(obj, ANY, ANY)
    conv_obj = validator2.convert(obj, _create_frame(Any, Any))
    assert conv_obj == -2


def test_generic():
    """
    Test conversion with generic types.
    """

    # convert list of int to list of str
    def func(obj: list[int]) -> list[str]:
        return [str(o) for o in obj]

    # only convert positive int
    def predicate_func(obj: list[int]) -> bool:
        assert isinstance(obj, list)
        assert all(isinstance(o, int) for o in obj)
        return all(o > 0 for o in obj)

    validator = TypeValidator(
        list[int], list[str], func=func, predicate_func=predicate_func
    )
    obj = [123]

    assert validator.check_match(Annotation(list[int]), Annotation(list[str]))
    assert validator.check_match(Annotation(list[Any]), Annotation(list[str]))
    assert not validator.check_match(Annotation(list[Any]), Annotation(list[int]))
    assert not validator.check_match(Annotation(list[float]), Annotation(list[str]))

    assert validator._check_convert(obj, Annotation(list[int]), Annotation(list[str]))
    assert not validator._check_convert(
        [-123], Annotation(list[int]), Annotation(list[str])
    )
    assert not validator._check_convert(
        ["123"], Annotation(list[int]), Annotation(list[str])
    )

    conv_obj = validator.convert(obj, _create_frame(list[int], list[str]))
    assert conv_obj == ["123"]

    conv_obj = validator.convert(obj, _create_frame(list[int], list[Any]))
    assert conv_obj == ["123"]


def test_subclass():
    """
    Test subclass of BaseGenericValidator.
    """

    class MyValidator(BaseGenericTypeValidator[str, int]):
        def can_convert(
            self, obj: str, source_annotation: Annotation, target_annotation: Annotation
        ) -> bool:
            _ = source_annotation, target_annotation
            return obj.isnumeric()

        def convert(self, obj: str, frame: ValidationFrame) -> int:
            _ = frame
            return int(obj)

    validator = MyValidator()
    obj = "123"

    assert validator.check_match(Annotation(str), Annotation(int))
    assert validator.can_convert(obj, Annotation(str), Annotation(int))
    assert not validator.can_convert("abc", Annotation(str), Annotation(int))

    assert validator._check_convert(obj, Annotation(str), Annotation(int))

    conv_obj = validator.convert(obj, _create_frame(str, int))
    assert conv_obj == 123


def test_registry():
    """
    Test converter registry.
    """

    def narrowable_str_to_int(s: str) -> int:
        """
        Convert str (or subclass) to int (not subclass).
        """
        return int(s)

    def narrowable_str_to_narrowable_int(s: str, frame: ValidationFrame) -> int:
        """
        Convert str (or subclass) to int (or subclass).
        """
        return frame.target_annotation.concrete_type(s)

    def int_to_str(i: int) -> str:
        """
        Convert int (not subclass) to str (not subclass).
        """
        assert isinstance(i, int)
        assert not isinstance(i, bool)
        return str(i)

    def narrowable_int_to_str(i: int) -> str:
        """
        Convert int (or subclass) to str (not subclass).
        """
        assert isinstance(i, int)
        assert isinstance(i, bool)
        return str(i)

    narrowable_str_to_int_validator = TypeValidator.from_func(narrowable_str_to_int)
    narrowable_str_to_narrowable_int_validator = TypeValidator.from_func(
        narrowable_str_to_narrowable_int, match_spec=MatchSpec(narrowable_target=True)
    )
    int_to_str_validator = TypeValidator.from_func(
        int_to_str, match_spec=MatchSpec(narrowable_source=False)
    )
    narrowable_int_to_str_validator = TypeValidator.from_func(narrowable_int_to_str)

    # register converters (will be checked in reverse order)
    registry = TypeValidatorRegistry()
    registry.register(narrowable_str_to_narrowable_int_validator)
    registry.register(narrowable_str_to_int_validator)
    registry.register(narrowable_int_to_str_validator)
    registry.register(int_to_str_validator)

    # use the registry
    obj: Any = "42"

    # str to int (not encompassing bool)
    validator = registry.find(obj, Annotation(str), Annotation(int))
    assert validator
    assert validator is narrowable_str_to_int_validator
    assert validator.convert(obj, _create_frame(str, int)) == 42

    # str to int (encompassing bool)
    validator = registry.find(obj, Annotation(str), Annotation(bool))
    assert validator
    assert validator is narrowable_str_to_narrowable_int_validator
    assert validator.convert(obj, _create_frame(str, bool)) is True

    # int (not encompassing bool) to str
    obj = 42
    validator = registry.find(obj, Annotation(int), Annotation(str))
    assert validator
    assert validator is int_to_str_validator
    assert validator.convert(obj, _create_frame(str, bool)) == "42"

    # int (encompassing bool) to str
    obj = True
    validator = registry.find(obj, Annotation(bool), Annotation(str))
    assert validator
    assert validator is narrowable_int_to_str_validator
    assert validator.convert(obj, _create_frame(str, bool)) == "True"

    # verify repr strings
    assert (
        str(narrowable_str_to_int_validator)
        == "TypeValidator(str[narrowable] -> int[!narrowable][widenable])"
    )
    assert (
        str(narrowable_str_to_narrowable_int_validator)
        == "TypeValidator(str[narrowable] -> int[narrowable][widenable])"
    )
    assert (
        str(int_to_str_validator)
        == "TypeValidator(int[!narrowable] -> str[!narrowable][widenable])"
    )
    assert (
        str(narrowable_int_to_str_validator)
        == "TypeValidator(int[narrowable] -> str[!narrowable][widenable])"
    )


def test_plain():
    """
    Test plain validators.
    """

    # lambda predicate
    predicate = PredicateValidator(lambda x: x > 0)
    obj = validate([1, 2, 3], list[Annotated[int, predicate]])
    assert obj == [1, 2, 3]

    with raises(ValidationError) as exc_info:
        _ = validate(
            [-1, 0, 1],
            list[Annotated[int, predicate]],
        )

    assert (
        str(exc_info.value)
        == """\
2 validation errors for list[typing.Annotated[int, PredicateValidator(<lambda>)]]
[0]=-1: int -> int: PredicateError
  Predicate failed: <lambda>
[1]=0: int -> int: PredicateError
  Predicate failed: <lambda>"""
    )

    # named-function predicate
    def positive_check(val: int) -> bool:
        return val > 0

    obj = validate([1, 2, 3], list[Annotated[int, PredicateValidator(positive_check)]])
    assert obj == [1, 2, 3]

    with raises(ValidationError) as exc_info:
        _ = validate(
            [-1, 0, 1],
            list[Annotated[int, PredicateValidator(positive_check)]],
        )

    assert (
        str(exc_info.value)
        == """\
2 validation errors for list[typing.Annotated[int, PredicateValidator(positive_check)]]
[0]=-1: int -> int: PredicateError
  Predicate failed: positive_check
[1]=0: int -> int: PredicateError
  Predicate failed: positive_check"""
    )

    # transformer raising exception (function also takes frame)
    def plain_validate(val: int, frame: ValidationFrame) -> int:
        _ = frame
        if val > 0:
            return val
        raise ValueError("Value not positive")

    validator = PlainValidator(plain_validate)
    obj = validate([1, 2, 3], list[Annotated[int, validator]])
    assert obj == [1, 2, 3]

    with raises(ValidationError) as exc_info:
        _ = validate([-1, 0, 1], list[Annotated[int, validator]])

    assert (
        str(exc_info.value)
        == """\
2 validation errors for list[typing.Annotated[int, PlainValidator(plain_validate)]]
[0]=-1: int -> int: ValueError
  Value not positive
[1]=0: int -> int: ValueError
  Value not positive"""
    )

    # transformer raising exception with mode=before
    def plain_validate_before(val: object) -> int:
        if not isinstance(val, int):
            raise TypeError(f"Invalid type: {type(val).__name__}")
        return val

    validator = PlainValidator(plain_validate_before, mode="before")
    obj = validate([1, 2, 3], list[Annotated[int, validator]])
    assert obj == [1, 2, 3]

    with raises(ValidationError) as exc_info:
        _ = validate(["1", 2.5, 3], list[Annotated[int, validator]])

    assert (
        str(exc_info.value)
        == """\
2 validation errors for list[typing.Annotated[int, PlainValidator(plain_validate_before)]]
[0]=1: str -> int: TypeError
  Invalid type: str
[1]=2.5: float -> int: TypeError
  Invalid type: float"""
    )


def test_plain_before_type_change():
    """
    Test plain validators with mode="before" which change the type of the object.
    """

    def parse_int(obj: object) -> object:
        return int(obj) if isinstance(obj, str) else obj

    def split(obj: object) -> object:
        return obj.split(",") if isinstance(obj, str) else obj

    to_int = PlainValidator(parse_int, mode="before")
    to_list = PlainValidator(split, mode="before")

    assert validate(["1", 2], list[Annotated[int, to_int]]) == [1, 2]

    # type-based validators are matched against the new type
    str_to_int = TypeValidator(str, int)
    assert validate("1,2", Annotated[list[int], to_list], str_to_int) == [1, 2]

    # validators still run in order, with the type returned by the previous one
    sources: list[Any] = []

    def record(obj: object, frame: ValidationFrame) -> object:
        sources.append(frame.source_annotation.raw)
        return obj

    recorder = PlainValidator(record, mode="before")
    assert validate("1", Annotated[int, recorder, to_int, recorder]) == 1
    assert sources == [str, int]

    # returning the wrong type is still an error
    with raises(ValidationError, match="list -> int: TypeError\n  No matching"):
        validate("1", Annotated[int, to_list])

    # errors afterwards refer to the new type
    positive = PredicateValidator(lambda obj: obj > 0)
    with raises(ValidationError, match="<root>=-1: int -> int: PredicateError"):
        validate("-1", Annotated[int, to_int, positive])


def test_int_validator():
    """
    Test IntValidator with lt/lte/gt/gte bounds.
    """

    # lt
    v = IntValidator(lt=10)
    assert validate(9, Annotated[int, v]) == 9
    with raises(ValidationError):
        validate(10, Annotated[int, v])
    with raises(ValidationError):
        validate(11, Annotated[int, v])

    # lte
    v = IntValidator(lte=10)
    assert validate(10, Annotated[int, v]) == 10
    with raises(ValidationError):
        validate(11, Annotated[int, v])

    # gt
    v = IntValidator(gt=0)
    assert validate(1, Annotated[int, v]) == 1
    with raises(ValidationError):
        validate(0, Annotated[int, v])
    with raises(ValidationError):
        validate(-1, Annotated[int, v])

    # gte
    v = IntValidator(gte=0)
    assert validate(0, Annotated[int, v]) == 0
    with raises(ValidationError):
        validate(-1, Annotated[int, v])

    # combined
    v = IntValidator(gt=0, lt=100)
    assert validate(50, Annotated[int, v]) == 50
    with raises(ValidationError):
        validate(0, Annotated[int, v])
    with raises(ValidationError):
        validate(100, Annotated[int, v])


def test_str_validator():
    """
    Test StrValidator with min/max length bounds.
    """

    v = StrValidator(min_len=2, max_len=5)
    assert validate("ab", Annotated[str, v]) == "ab"
    assert validate("abcde", Annotated[str, v]) == "abcde"
    with raises(ValidationError):
        validate("a", Annotated[str, v])
    with raises(ValidationError):
        validate("abcdef", Annotated[str, v])

    # only min
    v = StrValidator(min_len=3)
    assert validate("abc", Annotated[str, v]) == "abc"
    with raises(ValidationError):
        validate("ab", Annotated[str, v])

    # only max
    v = StrValidator(max_len=3)
    assert validate("abc", Annotated[str, v]) == "abc"
    with raises(ValidationError):
        validate("abcd", Annotated[str, v])


def test_email_validator():
    """
    Test EmailValidator checks for a valid email pattern.
    """

    v = EmailValidator()
    assert validate("user@example.com", Annotated[str, v]) == "user@example.com"
    assert (
        validate("a.b+tag@sub.domain.org", Annotated[str, v])
        == "a.b+tag@sub.domain.org"
    )

    with raises(ValidationError):
        validate("not-an-email", Annotated[str, v])
    with raises(ValidationError):
        validate("missing-at-sign.com", Annotated[str, v])
    with raises(ValidationError):
        validate("@example.com", Annotated[str, v])
    with raises(ValidationError):
        validate("user@.com", Annotated[str, v])
    with raises(ValidationError):
        validate("user@domain", Annotated[str, v])


def _create_frame(
    source_annotation: Any,
    target_annotation: Any,
    params: ValidationParams | None = None,
) -> ValidationFrame:
    return ValidationEngine().create_frame(
        source_annotation=Annotation(source_annotation),
        target_annotation=Annotation(target_annotation),
        params=params or ValidationParams(),
        context=None,
    )


def test_unresolved_type_params():
    """
    Test subclass which doesn't specify source and target types.
    """

    class MyValidator[T](BaseGenericTypeValidator[T, int]):
        def convert(self, obj: T, frame: ValidationFrame) -> int:
            raise NotImplementedError

    with raises(TypeError, match="cannot have unresolved TypeVars: got SourceT="):
        MyValidator()


def test_repr():
    """
    Test string representations.
    """
    validator = TypeValidator(str, int)
    registry = TypeValidatorRegistry(validator)
    engine = ValidationEngine(registry=registry)

    assert engine.registry is registry
    assert repr(registry) == f"ValidatorRegistry(validators=({validator},))"
    assert repr(engine) == f"ValidationEngine(registry={registry})"
    assert repr(EmailValidator()) == "EmailValidator()"
    assert (
        repr(_create_frame(str, int))
        == f"ValidationFrame(source={Annotation(str)}, target={Annotation(int)}, path=())"
    )
