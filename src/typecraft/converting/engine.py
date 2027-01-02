from __future__ import annotations

import itertools
from abc import ABC, abstractmethod
from collections.abc import Iterator, Mapping
from typing import Any, cast

from ..exceptions import BaseConversionError, ConversionErrorDetail
from ..inspecting.annotations import ANY, Annotation
from ..inspecting.generics import extract_arg
from ..types import (
    COLLECTION_TYPES,
    ValueCollectionType,
)
from ._types import (
    ERROR_SENTINEL,
    ErrorSentinel,
)
from .converter.base import BaseConversionFrame, BaseConversionParams
from .converter.plain import BasePlainConverter
from .converter.type import (
    BaseTypeConverter,
    BaseTypeConverterRegistry,
)
from .utils import (
    convert_to_dict,
    convert_to_list,
    convert_to_set,
    convert_to_tuple,
    select_ann_from_union,
)


class BaseConversionEngine[
    RegistryT: BaseTypeConverterRegistry,
    FrameT: BaseConversionFrame,
    ParamsT: BaseConversionParams,
    ExceptionT: BaseConversionError,
](ABC):
    """
    Base class for conversion engines.

    Orchestrates conversion process, containing common recursion logic with abstract
    hooks for validation/serialization-specific behavior.
    """

    _is_validating: bool
    """
    Whether this engine is for validating.
    """

    __registry_cls: type[RegistryT]
    """
    Registry class with which this engine is parameterized.
    """

    __frame_cls: type[FrameT]
    """
    Frame class with which this engine is parameterized.
    """

    __exception_cls: type[ExceptionT]
    """
    Exception class with which this engine is parameterized.
    """

    __user_registry: RegistryT
    """
    User-registered type-based converters.
    """

    def __init__(
        self,
        *,
        converters: tuple[BaseTypeConverter, ...] = (),
        registry: RegistryT | None = None,
    ):
        from ..validating import ValidationEngine

        # prepare registry and merge additional converters
        if converters and registry:
            user_registry = self.__registry_cls(*registry._converters, *converters)
        else:
            user_registry = registry or self.__registry_cls(*converters)

        self._is_validating = isinstance(self, ValidationEngine)
        self.__user_registry = user_registry

    def __repr__(self) -> str:
        return f"{type(self).__name__}(registry={self.__user_registry})"

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        cls.__registry_cls = cast(
            type[RegistryT],
            extract_arg(
                cls, BaseConversionEngine, "RegistryT", BaseTypeConverterRegistry
            ),
        )
        cls.__frame_cls = cast(
            type[FrameT],
            extract_arg(cls, BaseConversionEngine, "FrameT", BaseConversionFrame),
        )
        cls.__exception_cls = cast(
            type[ExceptionT],
            extract_arg(cls, BaseConversionEngine, "ExceptionT", BaseConversionError),
        )

    @property
    def registry(self) -> RegistryT:
        return self.__user_registry

    def create_frame(
        self,
        *,
        source_annotation: Annotation,
        target_annotation: Annotation,
        params: ParamsT | None,
        context: Any,
        path: tuple[str | int, ...] | None = None,
        seen: set[int] | None = None,
        errors: list[ConversionErrorDetail] | None = None,
    ) -> FrameT:
        """
        Create a frame bound to this engine for subsequent processing.
        """
        return self.__frame_cls(
            source_annotation=source_annotation,
            target_annotation=target_annotation,
            params=params,
            context=context,
            engine=self,
            path=path,
            seen=seen,
            errors=errors,
        )

    def invoke_process(self, obj: object, frame: FrameT) -> object:
        """
        Entry point for conversion which handles error aggregation.
        """
        processed_obj = self.process(obj, frame)

        # check if any errors were collected during conversion
        if frame.errors:
            ref_annotation = (
                frame.source_annotation
                if self._is_serializing
                else frame.target_annotation
            )
            raise self.__exception_cls(ref_annotation, frame.errors)

        assert not isinstance(processed_obj, ErrorSentinel)
        return processed_obj

    def process(self, obj: object, frame: FrameT) -> object | ErrorSentinel:
        """
        Main conversion dispatcher, wrapping type-based conversion with plain converters
        from `Annotated[...]` extras (before/after mode).
        """
        plain_converters = self._get_plain_converters(frame)

        # run plain "before" converters
        for pc in (pc for pc in plain_converters if pc.mode == "before"):
            try:
                new_obj = pc._invoke(obj, frame)
            except Exception as e:
                frame.append_error(obj, e)
                return ERROR_SENTINEL

            # validate based on the new object's type
            # - not applicable to serialization: source annotation describes the object
            # after plain "before" serializers
            if self._is_validating and new_obj is not obj:
                frame = frame._copy(source_annotation=Annotation(type(new_obj)))
            obj = new_obj

        # type-based dispatch
        result = self._process_inner(obj, frame)
        if isinstance(result, ErrorSentinel):
            return result

        # run plain "after" converters
        for pc in (pc for pc in plain_converters if pc.mode == "after"):
            try:
                result = pc._invoke(result, frame)
            except Exception as e:
                frame.append_error(result, e)
                return ERROR_SENTINEL

        return result

    def _process_inner(self, obj: object, frame: FrameT) -> object | ErrorSentinel:
        """
        Type-based conversion dispatcher.

        Walks the object recursively based on reference annotation, invoking type-based
        converters when conversion is needed.
        """
        # ensure object is an instance of source annotation
        # - would only fail if the user updated the validated data with invalid data,
        # or passed invalid data to serialize() along with an annotation
        if not frame.source_annotation.check_instance(obj, recurse=False):
            frame.append_error(
                obj,
                ValueError(
                    f'Object "{obj}" is not an instance of {frame.source_annotation}'
                ),
            )
            return ERROR_SENTINEL

        # if source is a union, select which specific annotation matches the object
        if frame.source_annotation.is_union:
            frame_ = frame._copy(
                source_annotation=select_ann_from_union(obj, frame.source_annotation)
            )
        else:
            frame_ = frame

        # debug asserts:
        # - can't validate/serialize FROM any: need to know the object type
        # - can't serialize TO any: must have a known supported target type
        # - can validate TO any: check_instance() will just return True
        assert frame_.source_annotation.raw != ANY
        if self._is_serializing:
            assert frame_.target_annotation != ANY

        # invoke conversion if needed
        if not frame_.target_annotation.check_instance(obj, recurse=False):
            return self.__invoke_conversion(obj, frame_)

        # check for a converter of the whole collection before recursing into items
        if collection_conversion := self.__find_collection_converter(obj, frame_):
            converter, target_annotation = collection_conversion
            return self.__invoke_conversion(
                obj, frame_._copy(target_annotation=target_annotation), converter
            )

        # if target is a union, select which specific annotation matches the object
        if frame_.target_annotation.is_union:
            frame_ = frame_._copy(
                target_annotation=select_ann_from_union(obj, frame_.target_annotation)
            )

        # process collections by recursing into them
        if issubclass(frame_.target_annotation.concrete_type, COLLECTION_TYPES):
            return self.__process_collection(obj, frame_)

        # no conversion needed, return as-is
        return obj

    def _get_plain_converters(self, frame: FrameT) -> list[BasePlainConverter[FrameT]]:
        """
        Collect plain converters from the relevant annotation's `Annotated[]` extras.

        Mirrors the validating/serializing split used for type converters in
        `__find_converter`.
        """
        extras = (
            frame.target_annotation.extras
            if self._is_validating
            else frame.source_annotation.extras
        )
        return [e for e in extras if isinstance(e, BasePlainConverter)]

    @abstractmethod
    def _get_builtin_registries(self, frame: FrameT) -> tuple[RegistryT, ...]:
        """
        Get builtin registries to use for conversion based on the parameters.
        """

    @property
    def _is_serializing(self) -> bool:
        """
        Whether this engine is for serializing.
        """
        return not self._is_validating

    def __process_collection(
        self, obj: object, frame: FrameT
    ) -> object | ErrorSentinel:
        """
        Process collection by recursing into items.

        We can only create built-in collection types; the user is responsible for
        recursing into custom subclasses thereof in a custom converter as the custom
        subclass may have a special construction interface.
        """
        target_type = frame.target_annotation.concrete_type
        assert isinstance(obj, target_type)  # should have gotten converted otherwise

        if issubclass(target_type, list):
            return convert_to_list(cast(ValueCollectionType, obj), frame)
        elif issubclass(target_type, tuple):
            return convert_to_tuple(cast(ValueCollectionType, obj), frame)
        elif issubclass(target_type, (set, frozenset)):
            return convert_to_set(cast(ValueCollectionType, obj), frame)
        else:
            assert issubclass(target_type, dict)
            return convert_to_dict(cast(Mapping, obj), frame)

    def __invoke_conversion(
        self, obj: object, frame: FrameT, converter: BaseTypeConverter | None = None
    ) -> object | ErrorSentinel:
        """
        Invoke conversion using the converter if given, otherwise the first one which
        matches.
        """
        if frame.target_annotation.is_union:
            # handle union
            converted_obj = self.__invoke_union_conversion(obj, frame)
        else:
            # handle single target type
            converted_obj = self.__invoke_type_conversion(obj, frame, converter)

        if isinstance(converted_obj, ErrorSentinel):
            return converted_obj

        # ensure conversion succeeded: converter should either raise exception during
        # conversion or return valid data
        possible_types = (
            tuple(a.concrete_type for a in frame.target_annotation.arg_annotations)
            if frame.target_annotation.is_union
            else (frame.target_annotation.concrete_type,)
        )
        if not any(isinstance(converted_obj, t) for t in possible_types):
            frame.append_error(
                obj,
                ValueError(
                    f"{self} failed: got {converted_obj} ({type(converted_obj)})"
                ),
            )
            return ERROR_SENTINEL

        # more thoroughly check type, can be expensive (possibly remove later)
        if not frame.target_annotation.check_instance(converted_obj):
            frame.append_error(
                obj,
                ValueError(
                    f"{self} failed: got {converted_obj} ({type(converted_obj)})"
                ),
            )
            return ERROR_SENTINEL

        return converted_obj

    def __invoke_union_conversion(
        self, obj: object, frame: FrameT
    ) -> object | ErrorSentinel:
        """
        Invoke conversion to union target type.
        """
        assert frame.target_annotation.is_union
        exceptions: list[tuple[Annotation, Exception]] = []

        # attempt each member of union
        assert len(frame.target_annotation.arg_annotations)
        for target_option in frame.target_annotation.arg_annotations:
            converted_obj, exception = self.__attempt_conversion(
                obj, frame, target_option
            )
            if converted_obj is not ERROR_SENTINEL:
                assert not exception
                return converted_obj

            # if exception is None, errors were already added to frame in
            # __attempt_conversion()
            if exception is None:
                return ERROR_SENTINEL

            exceptions.append((target_option, exception))

        # no union member converted
        error = "Errors during union member conversion:\n{}".format(
            "\n".join((f"  {t.name}: {e}" for t, e in exceptions))
        )
        exception = TypeError(error)
        frame.append_error(obj, exception)
        return ERROR_SENTINEL

    def __invoke_type_conversion(
        self, obj: object, frame: FrameT, converter: BaseTypeConverter | None
    ) -> object | ErrorSentinel:
        """
        Invoke conversion to a single (non-union) type.
        """
        assert not frame.target_annotation.is_union
        converted_obj, exception = self.__attempt_conversion(
            obj, frame, frame.target_annotation, converter
        )

        if converted_obj is not ERROR_SENTINEL:
            assert not exception
            return converted_obj

        # if exception is None, errors were already added to frame in
        # __attempt_conversion()
        if exception is not None:
            frame.append_error(obj, exception)

        return ERROR_SENTINEL

    def __attempt_conversion(
        self,
        obj: object,
        frame: FrameT,
        target_annotation: Annotation,
        converter: BaseTypeConverter | None = None,
    ) -> tuple[Any | ErrorSentinel, Exception | None]:
        converter = converter or next(
            self.__find_converters(obj, frame, target_annotation), None
        )
        if converter:
            frame_ = frame._copy(target_annotation=target_annotation)
            try:
                return (converter.convert(obj, frame_), None)
            except BaseConversionError as e:
                # nested conversion failed: add the nested errors directly to the
                # frame's error list
                # - these errors already have proper paths from the nested model
                for detail in e.errors:
                    frame.errors.append(detail)
                return (ERROR_SENTINEL, None)
            except Exception as e:
                # converter failed
                error = ValueError(f"{converter} failed: {e}")
                return (ERROR_SENTINEL, error)
        return (ERROR_SENTINEL, TypeError("No matching converters"))

    def __find_collection_converter(
        self, obj: object, frame: FrameT
    ) -> tuple[BaseTypeConverter, Annotation] | None:
        """
        Find converter for an object which is already the target type of collection, but
        has items which need to be converted. Returns the converter along with the
        specific target annotation.

        Only considers converters which state the item types of their target. Others may
        not convert the items, so it's left to converters for the items themselves.
        """
        for target_annotation in _flatten_union(frame.target_annotation):
            if not (
                issubclass(target_annotation.concrete_type, COLLECTION_TYPES)
                and target_annotation.check_instance(obj, recurse=False)
            ):
                continue
            for converter in self.__find_converters(obj, frame, target_annotation):
                if converter.target_annotation.args and _has_item_types(
                    converter.target_annotation
                ):
                    # no conversion needed if object is already valid; only checked if
                    # there's a converter since it can be expensive
                    if frame.target_annotation.check_instance(obj):
                        return None
                    return converter, target_annotation
        return None

    def __find_converters(
        self, obj: object, frame: FrameT, target_annotation: Annotation
    ) -> Iterator[BaseTypeConverter]:
        """
        Find all matching converters in order of precedence.
        """
        # try converters from annotation extras first (Annotated[])
        extras = (
            target_annotation.extras
            if self._is_validating
            else frame.source_annotation.extras
        )
        for extra in extras:
            if isinstance(extra, BaseTypeConverter) and extra._check_convert(
                obj, frame.source_annotation, target_annotation
            ):
                yield extra

        for registry in itertools.chain(
            (self.__user_registry,), self._get_builtin_registries(frame)
        ):
            yield from registry._find_all(
                obj, frame.source_annotation, target_annotation
            )


def _flatten_union(annotation: Annotation) -> Iterator[Annotation]:
    """
    Get members of a union, including nested ones, or the annotation itself if it's not
    a union.
    """
    if annotation.is_union:
        for arg in annotation.arg_annotations:
            yield from _flatten_union(arg)
    else:
        yield annotation


def _has_item_types(annotation: Annotation) -> bool:
    """
    Check whether the annotation states the types of all items at each level, e.g.
    `list[str]` rather than `list`, `list[Any]`, or `list[list]`.
    """
    if annotation.raw is Any:
        return False
    if annotation.args:
        return all(_has_item_types(a) for a in annotation.arg_annotations)
    return annotation.concrete_type not in COLLECTION_TYPES and not getattr(
        annotation.concrete_type, "__parameters__", ()
    )
