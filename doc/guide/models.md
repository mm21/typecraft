(models)=
# Models

`BaseModel` brings the conversion machinery onto a class. A model is a regular `@dataclass(kw_only=True)` under the hood &mdash; no custom metaclass &mdash; with field- and type-level validation, serialization, and aliasing layered on top.

## Defining a model

<!-- pyprojkit-example-start test="test/test_examples.py::test_model" part="define" show="code" -->
```python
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
```
<!-- pyprojkit-example-end -->

Validation errors at every level of nesting are aggregated into a single `ValidationError` with a path to each problem.

## Loading and dumping

`model_validate()` builds an instance from a mapping, and `model_serialize()` produces a JSON-compatible dictionary:

<!-- pyprojkit-example-start test="test/test_examples.py::test_model" part="load" -->
```python
data = {"name": "Eng", "members": [{"name": "Alice", "age": 30}]}

team = Team.model_validate(data)
print(team.members[0].name)
print(team.model_serialize())
```

```text
Alice
{'name': 'Eng', 'members': [{'name': 'Alice', 'age': 30}]}
```
<!-- pyprojkit-example-end -->

## Field validators and serializers

Use `@field_validator` and `@field_serializer` to attach custom logic to specific fields. Both decorators support a `mode` argument: `"before"` runs prior to type-based conversion, `"after"` runs once the value is the right type.

<!-- pyprojkit-example-start test="test/test_examples.py::test_field_validators" -->
```python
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
```

```text
alice
{'username': 'alice', 'tags': ['active', 'admin']}
```
<!-- pyprojkit-example-end -->

Omit field names to apply the validator/serializer to every field. Validators may take an optional `ValidationInfo` parameter to access the `FieldInfo`, the validation frame, and any user-defined `context`:

<!-- pyprojkit-example-start test="test/test_examples.py::test_validation_context" -->
```python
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
```

```text
15
```
<!-- pyprojkit-example-end -->

## Type-based validators and serializers

To attach `TypeValidator`s or `TypeSerializer`s scoped to a model (or a subset of its fields), use `@type_validators` / `@type_serializers`:

<!-- pyprojkit-example-start test="test/test_examples.py::test_type_validators" -->
```python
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
```

```text
{'raw': 1, 'custom': 2}
```
<!-- pyprojkit-example-end -->

Pass field names to scope a converter to specific fields, or omit them to apply it to all fields.

## Aliases

`Field(alias=...)` lets a model use a Pythonic field name internally while reading and writing a different key in serialized form. Pass `by_alias=True` to opt into the alias for either direction:

<!-- pyprojkit-example-start test="test/test_examples.py::test_aliases" -->
```python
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
```

```text
secret
{'api-key': 'secret'}
```
<!-- pyprojkit-example-end -->

## Validate on assignment

By default, validation runs only at construction time. Set `validate_on_assignment=True` to revalidate on every attribute assignment:

<!-- pyprojkit-example-start test="test/test_examples.py::test_validate_on_assignment" -->
```python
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
```

```text
1 validation error for Strict
count=5: str -> int: TypeError
  No matching converters
```
<!-- pyprojkit-example-end -->

## Forbidding extra fields

By default, extra fields passed to a model are silently ignored. Set `extra="forbid"` to raise on them:

<!-- pyprojkit-example-start test="test/test_examples.py::test_forbid_extra" -->
```python
from typecraft import BaseModel, ModelConfig, ValidationError


class Strict(BaseModel):
    model_config = ModelConfig(extra="forbid")

    name: str


try:
    Strict.model_validate({"name": "alice", "rogue": True})
except ValidationError as e:
    print(e)
```

```text
1 validation error for Strict
rogue: Extra field
```
<!-- pyprojkit-example-end -->
