"""
Examples shown in the documentation.

Examples are self-contained, so types are declared within functions and loosely typed
data is passed on purpose.
"""

# pyright: reportArgumentType=false, reportAttributeAccessIssue=false
# pyright: reportGeneralTypeIssues=false
# mypy: disable-error-code="arg-type, assignment, list-item, misc"

from pytest import mark


@mark.example
def test_annotation():
    from typing import Literal

    from typecraft import Annotation

    # basic types
    a = Annotation(int)
    print(a.raw, a.concrete_type)

    # generic types
    a = Annotation(list[int])
    print(a.origin, a.concrete_type, a.arg_annotations[0].raw)

    # unions
    a = Annotation(int | str)
    assert a.is_union
    print([arg.raw for arg in a.arg_annotations])

    # literals
    a = Annotation(Literal["a", "b", "c"])
    assert a.is_literal
    print(a.args)

    # type aliases are unwrapped
    type IntList = list[int]
    a = Annotation(IntList)
    print(a.origin, a.arg_annotations[0].raw)


@mark.example
def test_recursive_alias():
    # example: off
    from typecraft import Annotation

    # example: on
    type RecursiveAlias = list[RecursiveAlias] | int

    a = Annotation(RecursiveAlias)
    list_ann, int_ann = a.arg_annotations

    # the inner list[RecursiveAlias] is the same Annotation object as `a`
    assert list_ann.arg_annotations[0] is a
    # example: off
    assert int_ann.raw is int


@mark.example
def test_checks():
    from typing import Any, Literal

    from typecraft import is_instance, is_narrower

    # check if an object satisfies an annotation
    assert is_instance(1, int | str)
    assert is_instance([1, 2, "3"], list[int | str])
    assert not is_instance([1, 2, "3"], list[int])
    assert is_instance("a", Literal["a", "b", "c"])

    # check if one annotation is narrower (more specific) than another
    assert is_narrower(int, int | str)
    assert is_narrower(list[int], list[int | str])
    assert is_narrower(Literal["a"], Literal["a", "b"])

    # Any is both the top type and the bottom type
    assert is_narrower(int, Any)
    assert is_narrower(Any, int)


@mark.example
def test_annotated_metadata():
    from dataclasses import dataclass
    from typing import Annotated

    from typecraft import Annotation

    @dataclass
    class Unit:
        name: str

    a = Annotation(Annotated[float, Unit("meters"), "positive"])

    # the wrapped type
    print(a.raw, a.concrete_type)

    # extras preserved as a tuple in declaration order
    units = [e for e in a.extras if isinstance(e, Unit)]
    print(units[0].name)
    assert "positive" in a.extras


@mark.example
def test_validate():
    from datetime import date
    from typing import Annotated

    from typecraft import validate
    from typecraft.validating import TypeValidator

    # no conversions by default
    print(validate([1, 2, 3], list[int]))

    # builtin validators: convert to types which aren't JSON-serializable
    print(validate(["2026-01-01"], list[date], use_builtin_validators=True))

    # custom validators
    str_to_int = TypeValidator(str, int)
    print(validate(["1", "2", 3], list[int], str_to_int))

    # arbitrarily nested generics are walked recursively
    result = validate(
        [[("1", "2"), ("3", "4")], [("5", "6")]],
        list[list[list[int]]],
        str_to_int,
        TypeValidator(tuple, list),
    )
    print(result)

    # Annotated[] is transparent
    result = validate(
        ["1", "2", "3"],
        Annotated[list[int], "positive integers"],
        str_to_int,
    )
    print(result)


@mark.example
def test_validation_error():
    from typecraft import ValidationError, validate

    try:
        validate([1, 2, "3"], list[str | float])
    except ValidationError as e:
        print(e)


@mark.example
def test_serialize():
    import datetime

    from typecraft import serialize

    print(serialize((1, 2, 3)))
    print(serialize({1, 2, 3}))
    print(serialize({"a": [1, 2], "b": [3, 4]}))

    # datetimes are serialized to ISO-8601 strings
    print(serialize(datetime.date(2026, 1, 1)))


@mark.example
def test_type_validator():
    from typecraft import validate
    from typecraft.validating import TypeValidator

    class Celsius:
        degrees: float

        def __init__(self, degrees: float):
            self.degrees = degrees

    # convert from float to Celsius
    celsius_validator = TypeValidator(float, Celsius, func=lambda d: Celsius(d))

    result = validate(20.0, Celsius, celsius_validator)
    assert isinstance(result, Celsius)
    print(result.degrees)


@mark.example
def test_parameterized_validator():
    from typecraft import validate
    from typecraft.validating import TypeValidator

    # only convert lists of positive ints
    positive_validator = TypeValidator(
        list[int],
        tuple[str, ...],
        func=lambda obj: tuple(str(o) for o in obj),
        predicate_func=lambda obj: all(o > 0 for o in obj),
    )

    print(validate([1, 2, 3], tuple[str, ...], positive_validator))


@mark.example
def test_inline_converters():
    from typing import Annotated

    from typecraft import serialize, validate
    from typecraft.serializing import TypeSerializer
    from typecraft.validating import TypeValidator

    class MyClass:
        val: int

        def __init__(self, val: int):
            self.val = val

    MY_CLASS_VALIDATOR = TypeValidator(int, MyClass, func=lambda obj: MyClass(obj))
    MY_CLASS_SERIALIZER = TypeSerializer(MyClass, int, func=lambda obj: obj.val)

    type MyClassType = Annotated[MyClass, MY_CLASS_VALIDATOR, MY_CLASS_SERIALIZER]

    # validation discovers the inline validator
    validated = validate([0, 1, 2], list[MyClassType])
    assert all(isinstance(o, MyClass) for o in validated)

    # serialization discovers the inline serializer
    print(serialize(validated, source_type=list[MyClassType]))


@mark.example
def test_plain_validators():
    from typing import Annotated

    from typecraft import validate
    from typecraft.validating import PlainValidator, PredicateValidator

    # predicate
    positive = PredicateValidator(lambda x: x > 0)
    print(validate([1, 2, 3], list[Annotated[int, positive]]))

    # transformer (mode="before" runs prior to type-based validation)
    def parse_int(val: object) -> int:
        if isinstance(val, str):
            return int(val.strip())
        if isinstance(val, int):
            return val
        raise TypeError(f"cannot parse {type(val).__name__}")

    stripped = PlainValidator(parse_int, mode="before")
    print(validate(["  1  ", " 2", "3 "], list[Annotated[int, stripped]]))


@mark.example
def test_validator_library():
    from typing import Annotated

    from typecraft import validate
    from typecraft.lib import EmailValidator, IntValidator, StrValidator

    # numeric bounds
    type PortType = Annotated[int, IntValidator(gt=0, lt=65536)]
    print(validate(8080, PortType))

    # string length bounds
    type ShortStrType = Annotated[str, StrValidator(min_len=1, max_len=64)]
    print(validate("hello", ShortStrType))

    # email pattern
    type EmailType = Annotated[str, EmailValidator()]
    print(validate("user@example.com", EmailType))


@mark.example
def test_symmetric_converter():
    # example: off
    from typecraft import Annotation

    # example: on
    # example: part converter
    from typecraft.converting.converter.symmetric import BaseSymmetricTypeConverter
    from typecraft.serializing import SerializationFrame
    from typecraft.validating import ValidationFrame

    class RangeConverter(BaseSymmetricTypeConverter[list[int], range]):
        """
        `range` <-> `[start, stop, step]` list.
        """

        @classmethod
        def can_validate(cls, obj: list[int]) -> bool:
            return 1 <= len(obj) <= 3

        @classmethod
        def validate(cls, obj: list[int], frame: ValidationFrame) -> range:
            return range(*obj)

        @classmethod
        def serialize(cls, obj: range, frame: SerializationFrame) -> list[int]:
            return [obj.start, obj.stop, obj.step]

    # extract the validator/serializer
    validator = RangeConverter.as_validator()
    serializer = RangeConverter.as_serializer()

    # example: off
    assert validator.check_match(Annotation(list[int]), Annotation(range))
    assert serializer.check_match(Annotation(range), Annotation(list[int]))

    # example: on
    # example: part adapter
    from typecraft.adapter import Adapter
    from typecraft.serializing import TypeSerializerRegistry
    from typecraft.validating import TypeValidatorRegistry

    adapter = Adapter(
        range,
        validator_registry=TypeValidatorRegistry(RangeConverter.as_validator()),
        serializer_registry=TypeSerializerRegistry(RangeConverter.as_serializer()),
    )

    print(adapter.validate([0, 10]))
    print(adapter.serialize(range(10)))


@mark.example
def test_model():
    # example: part define
    from typecraft import BaseModel, ModelConfig
    from typecraft.validating import ValidationParams

    class Person(BaseModel):
        name: str
        age: int = 0

    class Team(BaseModel):
        # opt into builtin validators, e.g. to convert mappings to nested models
        model_config = ModelConfig(
            default_validation_params=ValidationParams(use_builtin_validators=True)
        )

        name: str
        members: list[Person]

    # nested models can be constructed directly...
    team = Team(name="Eng", members=[Person(name="Alice", age=30)])

    # ...or from plain dicts, which get validated recursively
    team = Team(name="Eng", members=[{"name": "Alice", "age": 30}])
    assert team.members[0].age == 30

    # example: part load
    data = {"name": "Eng", "members": [{"name": "Alice", "age": 30}]}

    team = Team.model_validate(data)
    print(team.members[0].name)
    print(team.model_serialize())


@mark.example
def test_field_validators():
    from typecraft import BaseModel, field_serializer, field_validator

    class Account(BaseModel):
        username: str
        tags: set[str]

        @field_validator("username", mode="before")
        @classmethod
        def normalize_username(cls, obj: object) -> object:
            return obj.strip().lower() if isinstance(obj, str) else obj

        @field_validator("username", mode="after")
        @classmethod
        def check_length(cls, obj: str) -> str:
            if not (3 <= len(obj) <= 32):
                raise ValueError("username must be 3-32 chars")
            return obj

        @field_serializer("tags")
        def sort_tags(self, obj: set[str]) -> list[str]:
            return sorted(obj)

    acct = Account(username="  Alice  ", tags={"admin", "active"})
    print(acct.username)
    print(acct.model_serialize())


@mark.example
def test_validation_context():
    from typecraft import BaseModel, field_validator, validate
    from typecraft.model.methods import ValidationInfo

    class Offset(BaseModel):
        value: int

        @field_validator
        def shift(self, obj: object, info: ValidationInfo) -> object:
            if isinstance(obj, int) and info.frame.context is not None:
                return obj + info.frame.context
            return obj

    # context is propagated through validate()
    offset = validate({"value": 10}, Offset, context=5, use_builtin_validators=True)
    print(offset.value)


@mark.example
def test_type_validators():
    from typing import Any

    from typecraft import BaseModel, type_serializers, type_validators
    from typecraft.serializing import TypeSerializer
    from typecraft.validating import TypeValidator

    class MyInt(int):
        pass

    class Container(BaseModel):
        raw: int
        custom: MyInt

        @type_validators("custom")
        @classmethod
        def validators(cls) -> tuple[TypeValidator[Any, Any], ...]:
            return (TypeValidator(int, MyInt, func=lambda obj: MyInt(obj)),)

        @type_serializers
        @classmethod
        def serializers(cls) -> tuple[TypeSerializer[Any, Any], ...]:
            return (TypeSerializer(MyInt, int, func=lambda obj: int(obj)),)

    c = Container(raw=1, custom=2)
    assert isinstance(c.custom, MyInt)
    print(c.model_serialize())


@mark.example
def test_aliases():
    from typecraft import BaseModel, Field
    from typecraft.serializing import SerializationParams
    from typecraft.validating import ValidationParams

    class Config(BaseModel):
        api_key: str = Field(alias="api-key")

    # load using the alias
    cfg = Config.model_validate(
        {"api-key": "secret"}, params=ValidationParams(by_alias=True)
    )
    print(cfg.api_key)

    # dump using the alias
    print(cfg.model_serialize(params=SerializationParams(by_alias=True)))


@mark.example
def test_validate_on_assignment():
    from typecraft import BaseModel, ModelConfig, ValidationError

    class Strict(BaseModel):
        model_config = ModelConfig(validate_on_assignment=True)

        count: int = 0

    s = Strict()
    s.count = 5

    try:
        s.count = "5"
    except ValidationError as e:
        print(e)


@mark.example
def test_forbid_extra():
    from typecraft import BaseModel, ModelConfig, ValidationError

    class Strict(BaseModel):
        model_config = ModelConfig(extra="forbid")

        name: str

    try:
        Strict.model_validate({"name": "alice", "rogue": True})
    except ValidationError as e:
        print(e)


@mark.example
def test_toml_document():
    # example: part define
    from tomlkit.items import Integer, String

    from typecraft import Field
    from typecraft.extras.toml import BaseDocument, BaseInlineTable, BaseTable

    class ServerTable(BaseTable):
        host: String
        port: Integer

    class CredentialsInline(BaseInlineTable):
        user: str
        password: str

    class Config(BaseDocument):
        name: String
        server: ServerTable = Field(alias="server")
        credentials: CredentialsInline
        optional_note: str | None = None

    # example: part round-trip
    from pathlib import Path

    config = Config.loads("""\
name = "my-service"
credentials = {user = "admin", password = "hunter2"}

[server]
host = "0.0.0.0"
port = 8080
""")

    assert config.server.port == 8080

    # mutate freely; the underlying tomlkit document tracks changes
    config.server.port = 9090
    config.optional_note = "patched"

    # dump preserves the original structure plus our edits
    print(config.dumps())

    # or write straight to a file
    config.dump(Path("config.toml"))

    # example: part assign
    new_server = ServerTable(host="127.0.0.1", port=8000)
    config.server = new_server

    # the new table is now part of the same document
    assert config.tomlkit_obj["server"]["port"] == 8000

    config.optional_note = None
    assert "optional_note" not in config.tomlkit_obj


@mark.example
def test_toml_arrays():
    from tomlkit.items import String

    from typecraft.extras.toml import AoTWrapper, ArrayWrapper, BaseDocument, BaseTable

    class Endpoint(BaseTable):
        path: String
        method: String

    class API(BaseDocument):
        allowed_ports: ArrayWrapper[int]
        grid: ArrayWrapper[ArrayWrapper[int]]
        endpoints: AoTWrapper[Endpoint]

    # example: off
    api = API.loads("""\
allowed_ports = [80, 443]
grid = [[1, 2], [3, 4]]

[[endpoints]]
path = "/users"
method = "GET"
""")
    assert list(api.allowed_ports) == [80, 443]
    assert [list(row) for row in api.grid] == [[1, 2], [3, 4]]
    assert [(e.path, e.method) for e in api.endpoints] == [("/users", "GET")]
