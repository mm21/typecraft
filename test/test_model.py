"""
Tests for decorator-based validator/serializer registration.
"""

from typing import Any

from pytest import raises

from typecraft.converting.serializer import (
    SerializationParams,
    TypeSerializer,
)
from typecraft.exceptions import SerializationError, ValidationError
from typecraft.model.base import BaseModel, ModelConfig
from typecraft.model.fields import Field
from typecraft.model.methods import (
    FieldValidatorInfo,
    ValidationInfo,
    field_serializer,
    field_validator,
    type_serializers,
    type_validators,
)
from typecraft.serializing import serialize
from typecraft.validating import TypeValidator, ValidationParams, validate

from .converters import INT_VALIDATOR, STR_VALIDATOR


class BasicTest(BaseModel):
    a: int = 123
    b: str = "abc"


class UnionTest(BaseModel):
    model_config = ModelConfig(validate_on_assignment=True)

    a: int | str = 123


class ValidateOnAssignmentTest(BaseModel):
    model_config = ModelConfig(validate_on_assignment=True)

    a: int = 123
    b: str = "abc"


class CoercionTest(BaseModel):
    a: int = 123
    b: str = "abc"

    @type_validators
    @classmethod
    def coerce(cls) -> tuple[TypeValidator, ...]:
        return (INT_VALIDATOR, STR_VALIDATOR)


class NestedTest(BaseModel):
    basic: BasicTest
    union: UnionTest


class NestedInvalidTest(BaseModel):
    basic: BasicTest
    union: UnionTest

    @field_validator("basic")
    @classmethod
    def validate_basic(cls, obj: object) -> object:
        assert isinstance(obj, dict)
        return BasicTest(**obj)

    @field_validator("union")
    @classmethod
    def validate_union(cls, obj: object) -> object:
        assert isinstance(obj, dict)
        return UnionTest(**obj)


class MyInt(int):
    """
    Custom integer for testing validators/serializers.
    """


class FieldValidatorTest(BaseModel):
    """
    Test field-level validators with decorator.
    """

    a: MyInt
    b: int | None = None

    @field_validator
    def validate_a_before_1(self, obj: object, info: ValidationInfo) -> object:
        """
        Demonstrate passing info and using an instance method.
        """
        assert isinstance(self, FieldValidatorTest)
        assert info.field_info.name in {"a", "b"}
        if info.field_info.name == "b":
            if obj is not None:
                assert info.frame.context == 100
                assert isinstance(obj, int)
                return obj + info.frame.context
            else:
                assert info.frame.context is None
        return obj

    @field_validator("a", mode="before")
    @classmethod
    def validate_a_before_2(cls, obj: object) -> object:
        """
        Convert string to int before builtin validation.
        """
        assert issubclass(cls, FieldValidatorTest)
        if isinstance(obj, (str, int)):
            return MyInt(int(obj))
        return obj

    @field_validator("a", mode="after")
    @classmethod
    def validate_a_after(cls, obj: object) -> object:
        """
        Ensure value is positive after validation.
        """
        assert isinstance(obj, MyInt)
        if obj < 1:
            raise ValueError("Value must be positive")
        return obj


class FieldValidatorAllFieldsTest(BaseModel):
    """
    Test field validators that apply to all fields.
    """

    a: int
    b: int

    @field_validator(mode="before")
    @classmethod
    def validate_all_before(cls, obj: object) -> object:
        """
        Convert string to int for all fields.
        """
        if isinstance(obj, str):
            return int(obj)
        return obj

    @field_validator(mode="after")
    @classmethod
    def validate_all_after(cls, obj: object, info: ValidationInfo) -> object:
        """
        Ensure all int values are positive.
        """
        if isinstance(obj, int):
            assert obj > 0, f"Field {info.field_info.name} must be positive"
        return obj


class FieldSerializerTest(BaseModel):
    """
    Test field-level serializer.
    """

    my_set1: set[int]
    my_set2: set[int]

    @field_serializer("my_set1", mode="before")
    def serialize_my_set1(self, obj: set[int]) -> list[int]:
        assert isinstance(obj, set)
        return sorted(v + 1 for v in obj)

    @field_serializer("my_set2", mode="after")
    def serialize_my_set2(self, obj: list[int]) -> list[int]:
        assert isinstance(obj, list)
        return [v - 1 for v in obj]


class FieldSerializerAllFieldsTest(BaseModel):
    """
    Test field serializers that apply to all fields.
    """

    a: MyInt
    b: MyInt

    @field_serializer
    def serialize_all(self, obj: object) -> int:
        """
        Serialize all MyInt fields back to int.
        """
        assert isinstance(obj, MyInt)
        return int(obj)


class TypeValidatorsTest(BaseModel):
    """
    Test type-based validators via decorator.
    """

    my_int: MyInt
    my_int2: MyInt

    @type_validators("my_int")
    @classmethod
    def validators(cls) -> tuple[TypeValidator, ...]:
        return (
            TypeValidator(
                int,
                MyInt,
                func=lambda obj: MyInt(obj),
            ),
        )


class TypeSerializersTest(BaseModel):
    """
    Test type-based serializers via decorator.
    """

    my_int: MyInt

    @type_serializers
    @classmethod
    def serializers(cls) -> tuple[TypeSerializer, ...]:
        return (
            TypeSerializer(
                MyInt,
                int,
                func=lambda obj: obj,
            ),
        )


class LoadDumpTest(BaseModel):
    test_field: int = Field(alias="test-field")


class MultipleFieldValidatorTest(BaseModel):
    """
    Test multiple validators on same field.
    """

    a: int

    @field_validator("a", mode="before")
    @classmethod
    def strip_whitespace(cls, obj: object) -> object:
        """
        Strip whitespace if string.
        """
        if isinstance(obj, str):
            return obj.strip()
        return obj

    @field_validator("a", mode="before")
    @classmethod
    def convert_to_int(cls, obj: object) -> object:
        """
        Convert string to int.
        """
        if isinstance(obj, str):
            return int(obj)
        return obj


class CombinedValidatorSerializerTest(BaseModel):
    """
    Test combining type-based validators/serializers with field validators/serializers.
    """

    my_int: MyInt
    plain_int: int

    @type_validators
    @classmethod
    def validators(cls) -> tuple[TypeValidator[Any, Any], ...]:
        return (
            TypeValidator(
                int,
                MyInt,
                func=lambda obj: MyInt(obj),
            ),
        )

    @type_serializers
    @classmethod
    def serializers(cls) -> tuple[TypeSerializer[Any, Any], ...]:
        return (
            TypeSerializer(
                int,
                MyInt,
                func=lambda obj: obj.val,
            ),
        )

    @field_validator("plain_int", mode="before")
    @classmethod
    def validate_plain(cls, obj: object) -> object:
        """
        Convert string to int.
        """
        if isinstance(obj, str):
            return int(obj)
        return obj


class ExtraFieldTest(BasicTest):
    model_config = ModelConfig(
        extra="forbid",
        default_validation_params=ValidationParams(use_builtin_validators=True),
    )


class NestedExtraFieldTest(BaseModel):
    model_config = ModelConfig(
        default_validation_params=ValidationParams(use_builtin_validators=True)
    )

    extra_field_test: ExtraFieldTest


def test_basic():
    dc = BasicTest()

    # not validated on assignment
    dc.a = "321"  # type: ignore

    dc.a = 321
    dc.b = "cba"
    assert dc.a, dc.b == (321, "cba")


def test_union():
    dc = UnionTest()
    assert dc.a == 123

    dc.a = "abc"
    assert dc.a == "abc"

    with raises(ValidationError):
        dc.a = 123.0  # type: ignore


def test_validate_on_assignment():
    dc = ValidateOnAssignmentTest()

    with raises(ValidationError) as exc_info:
        dc.a = "321"  # type: ignore

    assert (
        str(exc_info.value)
        == """\
1 validation error for ValidateOnAssignmentTest
a=321: str -> int: TypeError
  No matching converters"""
    )

    dc = CoercionTest(a="321")  # type: ignore
    assert dc.a == 321

    # not validated upon assignment
    dc.a = "321"  # type: ignore
    assert dc.a == "321"


def test_nested():
    # pass nested dataclasses
    _ = NestedTest(basic=BasicTest(), union=UnionTest())

    basic_dict = {"a": 123, "b": "cba"}
    union_dict = {"a": 321}
    nested_dict = {"basic": basic_dict, "union": union_dict}

    # pass dicts, will get converted to dataclasses
    dc = NestedTest.model_validate(
        nested_dict, params=ValidationParams(use_builtin_validators=True)
    )
    assert dc.basic.a == 123
    assert dc.basic.b == "cba"
    assert dc.union.a == 321

    dump = dc.model_serialize()
    assert dump == nested_dict


def test_nested_invalid():

    basic_dict = {"a": "123", "b": 123}
    union_dict = {"a": 1.5}
    nested_dict = {"basic": basic_dict, "union": union_dict}

    with raises(ValidationError) as exc_info:
        _ = NestedTest.model_validate(
            nested_dict,
            params=ValidationParams(use_builtin_validators=True),
        )

    assert (
        str(exc_info.value)
        == """\
3 validation errors for NestedTest
basic.a=123: str -> int: TypeError
  No matching converters
basic.b=123: int -> str: TypeError
  No matching converters
union.a=1.5: float -> int | str: TypeError
  Errors during union member conversion:
    int: No matching converters
    str: No matching converters"""
    )


def test_field_validator():
    """
    Test @field_validator decorator with specific fields.
    """
    # string gets converted to int via before validator
    dc = FieldValidatorTest(a="123")  # type: ignore
    assert isinstance(dc.a, MyInt)
    assert dc.a == 123

    # after validator ensures positive
    with raises(ValidationError, match="Value must be positive"):
        _ = FieldValidatorTest(a=MyInt(0))

    # context gets propagated
    dc = validate(
        {"a": 123, "b": 321},
        FieldValidatorTest,
        context=100,
        use_builtin_validators=True,
    )
    assert dc.a == 123
    assert dc.b == 421


def test_field_validator_all_fields():
    """
    Test @field_validator decorator without field names (applies to all).
    """
    # both fields get string-to-int conversion
    dc = FieldValidatorAllFieldsTest(a="123", b="456")  # type: ignore
    assert dc.a == 123
    assert dc.b == 456

    # after validator ensures positive for all fields
    with raises(ValidationError, match="Field a must be positive"):
        _ = FieldValidatorAllFieldsTest(a=0, b=1)

    with raises(ValidationError, match="Field b must be positive"):
        _ = FieldValidatorAllFieldsTest(a=1, b=0)


def test_field_serializer():
    """
    Test @field_serializer decorator with specific fields.
    """
    dc = FieldSerializerTest(my_set1={1, 2, 3}, my_set2={1, 2, 3})

    dump = dc.model_serialize()
    assert dump == {"my_set1": [2, 3, 4], "my_set2": [0, 1, 2]}


def test_field_serializer_all_fields():
    """
    Test @field_serializer decorator without field names (applies to all).
    """
    dc = FieldSerializerAllFieldsTest(a=MyInt(123), b=MyInt(456))
    assert isinstance(dc.a, MyInt)
    assert isinstance(dc.b, MyInt)
    assert dc.a == 123
    assert dc.b == 456

    dump = dc.model_serialize()
    assert dump == {"a": 123, "b": 456}


def test_type_validators():
    """
    Test @type_validators decorator.
    """
    dc = TypeValidatorsTest(my_int=123, my_int2=MyInt(321))  # type: ignore
    assert isinstance(dc.my_int, MyInt)
    assert dc.my_int == 123
    assert dc.my_int2 == 321

    # type-based validator not applied to my_int2
    with raises(ValidationError) as exc_info:
        _ = dc(TypeValidatorsTest(my_int=123, my_int2=321))  # type: ignore

    assert (
        str(exc_info.value)
        == """\
1 validation error for TypeValidatorsTest
my_int2=321: int -> MyInt: TypeError
  No matching converters"""
    )


def test_type_serializers():
    """
    Test @type_serializers decorator.
    """
    dc = TypeSerializersTest(my_int=MyInt(123))
    assert isinstance(dc.my_int, MyInt)
    assert dc.my_int == 123

    dump = dc.model_serialize()
    assert dump == {"my_int": 123}


def test_load_dump():
    # without alias
    dc = LoadDumpTest.model_validate({"test_field": 123})
    assert dc.test_field == 123
    dump = dc.model_serialize()
    assert dump["test_field"] == 123

    # with alias
    dc = LoadDumpTest.model_validate(
        {"test-field": 123}, params=ValidationParams(by_alias=True)
    )
    assert dc.test_field == 123
    dump = dc.model_serialize(params=SerializationParams(by_alias=True))
    assert dump["test-field"] == 123


def test_list():
    obj = [{}, {"a": 321, "b": "cba"}]
    validated = validate(obj, list[BasicTest], use_builtin_validators=True)

    assert len(validated) == 2
    assert all(isinstance(o, BasicTest) for o in validated)

    serialized = serialize(validated)
    assert serialized == [{"a": 123, "b": "abc"}, {"a": 321, "b": "cba"}]


def test_multiple_field_validators():
    """
    Test multiple validators on same field execute in order.
    """
    dc = MultipleFieldValidatorTest(a="  123  ")  # type: ignore
    assert dc.a == 123


def test_combined_validators_serializers():
    """
    Test combining type-based and field-level validators/serializers.
    """
    dc = CombinedValidatorSerializerTest(my_int=123, plain_int="456")  # type: ignore
    assert isinstance(dc.my_int, MyInt)
    assert dc.my_int == 123
    assert dc.plain_int == 456

    dump = dc.model_serialize()
    assert dump == {"my_int": 123, "plain_int": 456}


def test_extra_field():
    obj = {"a": "123", "b": "abc", "c": "nonexistent"}

    # ensure no error with default config (extra="ignore")
    _ = BasicTest(c=123)  # type: ignore

    with raises(ValidationError) as exc_info:
        _ = ExtraFieldTest(**obj)  # type: ignore

    assert (
        str(exc_info.value)
        == """\
2 validation errors for ExtraFieldTest
a=123: str -> int: TypeError
  No matching converters
c: Extra field"""
    )

    with raises(ValidationError) as exc_info:
        _ = NestedExtraFieldTest.model_validate({"extra_field_test": obj})

    assert (
        str(exc_info.value)
        == """\
2 validation errors for NestedExtraFieldTest
extra_field_test.a=123: str -> int: TypeError
  No matching converters
extra_field_test.c: Extra field"""
    )


def test_missing_field():
    obj = {"basic": BasicTest(a=123, b="abc")}

    with raises(ValidationError) as exc_info:
        _ = NestedTest(**obj)  # type: ignore

    assert (
        str(exc_info.value)
        == """\
1 validation error for NestedTest
union: Missing field"""
    )


def test_nested_invalid_optional():
    """
    Test that errors in an optional nested model are reported.
    """
    with raises(ValidationError) as exc_info:
        validate({"a": "x"}, BasicTest | None, use_builtin_validators=True)

    assert (
        str(exc_info.value)
        == """\
1 validation error for test.test_model.BasicTest | None
a=x: str -> int: TypeError
  No matching converters"""
    )


def test_serialize_invalid():
    """
    Test that serialization errors of all fields, including nested ones, are aggregated.
    """

    class NonSerializable:
        pass

    class Inner(BaseModel):
        a: NonSerializable

    class Outer(BaseModel):
        b: NonSerializable
        c: Inner

    obj = NonSerializable()
    with raises(SerializationError) as exc_info:
        Outer(b=obj, c=Inner(a=obj)).model_serialize()

    assert [e.path for e in exc_info.value.errors] == ["b", "c.a"]


def test_type_serializers_field_names():
    """
    Test type-based serializers which only apply to specific fields.
    """

    class FieldNamesTest(BaseModel):
        a: complex
        b: complex

        @type_serializers("a")
        @classmethod
        def a_serializers(cls) -> tuple[TypeSerializer, ...]:
            return (TypeSerializer(complex, str, func=lambda obj: str(obj)),)

        @type_serializers("b")
        @classmethod
        def b_serializers(cls) -> tuple[TypeSerializer, ...]:
            return (TypeSerializer(complex, float, func=lambda obj: abs(obj)),)

    assert FieldNamesTest(a=1j, b=2j).model_serialize() == {"a": "1j", "b": 2.0}


def test_invalid_field_validator():
    """
    Test field validator with an unexpected number of arguments.
    """
    with raises(TypeError, match="unexpected number of args, must be 2 or 3: got 1"):

        class _(BaseModel):
            a: int

            @field_validator("a")  # type: ignore
            def validate_a(self) -> object:
                return None


def test_missing_annotation():
    """
    Test field with an empty annotation.
    """

    class EmptyAnnotationTest(BaseModel):
        a: ""  # type: ignore # noqa: F722

    with raises(TypeError, match="Field 'a' does not have an annotation"):
        EmptyAnnotationTest.model_build()


def test_converter_info_repr():
    """
    Test string representation of info for a decorated method.
    """

    def func(self: BaseModel, obj: object) -> object:
        return obj

    info = FieldValidatorInfo(func, ("a",), "after")
    assert repr(info) == f"FieldValidatorInfo(func={func}, field_names=('a',))"


def test_serialize_nested():
    """
    Test that aliases and field serializers of nested models are used.
    """

    class Inner(BaseModel):
        a: int = Field(alias="a-alias")

        @field_serializer("a")
        def serialize_a(self, obj: int) -> str:
            return str(obj)

    class Outer(BaseModel):
        inner: Inner
        inners: list[Inner]

    inner = Inner(a=1)
    outer = Outer(inner=inner, inners=[inner])

    assert serialize(inner) == {"a": "1"}
    assert serialize(inner, by_alias=True) == {"a-alias": "1"}
    assert serialize(outer) == {"inner": {"a": "1"}, "inners": [{"a": "1"}]}
    assert outer.model_serialize(params=SerializationParams(by_alias=True)) == {
        "inner": {"a-alias": "1"},
        "inners": [{"a-alias": "1"}],
    }


def test_union_of_collections():
    """
    Test field with a union of collections, including of models.
    """

    class First(BaseModel):
        a: int

    class Second(BaseModel):
        a: int

    class UnionFieldTest(BaseModel):
        value: list[First] | list[Second] | dict[str, First] | dict[str, Second] | None

    second = Second(a=1)
    for value in ([second], {"a": second}, None, []):
        assert UnionFieldTest(value=value).value is value  # type: ignore

    # mappings aren't valid for any member, so are converted to the first one
    model = UnionFieldTest.model_validate(
        {"value": [{"a": 1}]}, params=ValidationParams(use_builtin_validators=True)
    )
    assert isinstance(model.value, list)
    assert type(model.value[0]) is First
