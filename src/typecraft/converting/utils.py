from __future__ import annotations

import contextlib
import itertools
from collections.abc import Generator, Iterable, Mapping, Sized
from typing import Any, TypeVar

from ..inspecting.annotations import ANY, Annotation, extract_tuple_args
from ..inspecting.generics import extract_args
from ..types import COLLECTION_TYPES
from ._types import ERROR_SENTINEL, ErrorSentinel
from .converter.base import BaseConversionFrame


def convert_to_list(
    obj: Iterable, frame: BaseConversionFrame, /, *, construct: bool = False
) -> list | ErrorSentinel:
    """
    Convert collection to list.
    """
    target_type = frame.target_annotation.concrete_type
    assert issubclass(target_type, list)

    sized_obj = obj if isinstance(obj, Sized) else list(obj)

    # extract item annotations
    source_item_anns = _extract_value_item_anns(sized_obj, frame.source_annotation)
    target_item_ann = _extract_value_item_ann(frame.target_annotation, list)

    # create list of validated items
    converted_objs = [
        frame.recurse(
            o,
            i,
            source_annotation=(
                source_item_anns[i]
                if isinstance(source_item_anns, tuple)
                else source_item_anns
            ),
            target_annotation=target_item_ann,
        )
        for i, o in enumerate(sized_obj)
    ]

    if any(o is ERROR_SENTINEL for o in converted_objs):
        # conversions failed; errors already added to frame
        return ERROR_SENTINEL
    elif isinstance(obj, target_type) and all(
        o is n for o, n in zip(sized_obj, converted_objs, strict=False)
    ):
        # have correct type and no conversions were done: return the original object
        return obj
    elif target_type is list:
        # have a list (not a subclass thereof): return the newly created list
        return converted_objs
    elif construct:
        # construct list subclass
        return target_type(converted_objs)

    exception = ValueError(
        f"Cannot construct instance of target type {target_type}; create a custom converter for it"
    )
    frame.append_error(obj, exception)
    return ERROR_SENTINEL


def convert_to_tuple(
    obj: Iterable, frame: BaseConversionFrame, /, *, construct: bool = False
) -> tuple | ErrorSentinel:
    """
    Convert collection to tuple.
    """
    target_type = frame.target_annotation.concrete_type
    assert issubclass(target_type, tuple)

    # validate non-variadic tuple: input can't be set
    if (
        len(frame.target_annotation.arg_annotations)
        and frame.target_annotation.arg_annotations[-1].raw is not ...
        and isinstance(obj, (set, frozenset))
    ):
        exception = ValueError(
            f"Can't convert from set to fixed-length tuple as items would be in random order: {obj}"
        )
        frame.append_error(obj, exception)
        return ()

    sized_obj = obj if isinstance(obj, Sized) else list(obj)

    # extract item annotations
    source_item_anns = _extract_value_item_anns(sized_obj, frame.source_annotation)
    target_item_anns = extract_tuple_args(frame.target_annotation)

    if isinstance(target_item_anns, tuple) and len(target_item_anns) != len(sized_obj):
        exception = ValueError(
            f"Tuple length mismatch: expected {len(target_item_anns)} from target annotation {frame.target_annotation}, got {len(sized_obj)}: {sized_obj}"
        )
        frame.append_error(obj, exception)
        return ()

    # create tuple of validated items
    converted_objs = tuple(
        frame.recurse(
            o,
            i,
            source_annotation=(
                source_item_anns[i]
                if isinstance(source_item_anns, tuple)
                else source_item_anns
            ),
            target_annotation=(
                target_item_anns[i]
                if isinstance(target_item_anns, tuple)
                else target_item_anns
            ),
        )
        for i, o in enumerate(sized_obj)
    )

    if any(o is ERROR_SENTINEL for o in converted_objs):
        # conversions failed; errors already added to frame
        return ERROR_SENTINEL
    elif isinstance(obj, target_type) and all(
        o is v for o, v in zip(sized_obj, converted_objs, strict=False)
    ):
        # have correct type and no conversions were done: return the original object
        return obj
    elif target_type is tuple:
        # have a tuple (not a subclass thereof): return the newly created tuple
        return converted_objs
    elif construct:
        return target_type(converted_objs)

    exception = ValueError(
        f"Cannot construct instance of target type {target_type}; create a custom converter for it"
    )
    frame.append_error(obj, exception)
    return ERROR_SENTINEL


def convert_to_set(
    obj: Iterable, frame: BaseConversionFrame, /, *, construct: bool = False
) -> set | frozenset | ErrorSentinel:
    """
    Convert collection to set.
    """
    target_type = frame.target_annotation.concrete_type
    assert issubclass(target_type, (set, frozenset))

    sized_obj = obj if isinstance(obj, Sized) else list(obj)

    # extract item annotations
    source_item_anns = _extract_value_item_anns(sized_obj, frame.source_annotation)
    target_item_ann = _extract_value_item_ann(
        frame.target_annotation,
        frozenset if issubclass(target_type, frozenset) else set,
    )

    # create set of validated items
    converted_objs = {
        frame.recurse(
            o,
            i,
            source_annotation=(
                source_item_anns[i]
                if isinstance(source_item_anns, tuple)
                else source_item_anns
            ),
            target_annotation=target_item_ann,
        )
        for i, o in enumerate(sized_obj)
    }

    if any(o is ERROR_SENTINEL for o in converted_objs):
        # conversions failed; errors already added to frame
        return ERROR_SENTINEL
    elif isinstance(obj, target_type):
        obj_ids = {id(o) for o in sized_obj}
        if all(id(o) in obj_ids for o in converted_objs):
            # have correct type and no conversions were done: return the original object
            return obj
    if target_type in (set, frozenset):
        # have a set (not a subclass thereof): return the newly created set
        return converted_objs if target_type is set else frozenset(converted_objs)
    elif construct:
        return target_type(converted_objs)

    exception = ValueError(
        f"Cannot construct instance of target type {target_type}; create a custom converter for it"
    )
    frame.append_error(obj, exception)
    return ERROR_SENTINEL


def convert_to_dict(
    obj: Mapping, frame: BaseConversionFrame, /, *, construct: bool = False
) -> dict | ErrorSentinel:
    """
    Convert mapping to dict.
    """
    target_type = frame.target_annotation.concrete_type
    assert issubclass(target_type, dict)

    # extract item annotations
    source_key_ann, source_value_ann = _extract_mapping_item_ann(
        frame.source_annotation
    )
    target_key_ann, target_value_ann = _extract_mapping_item_ann(
        frame.target_annotation
    )

    # create dict of validated items
    converted_objs = {
        frame.recurse(
            k,
            f"key[{i}]",
            source_annotation=source_key_ann,
            target_annotation=target_key_ann,
        ): frame.recurse(
            v,
            str(k),
            source_annotation=source_value_ann,
            target_annotation=target_value_ann,
        )
        for i, (k, v) in enumerate(obj.items())
    }

    if any(
        o is ERROR_SENTINEL
        for o in itertools.chain(converted_objs.keys(), converted_objs.values())
    ):
        # conversions failed; errors already added to frame
        return ERROR_SENTINEL
    elif isinstance(obj, target_type) and all(
        k_obj is k_conv and obj[k_obj] is converted_objs[k_conv]
        for k_obj, k_conv in zip(obj, converted_objs, strict=False)
    ):
        # have correct type and no conversions were done; return the original object
        return obj
    elif target_type is dict:
        # have a dict (not a subclass thereof), return the newly created dict
        return converted_objs
    elif construct:
        return target_type(converted_objs)

    exception = ValueError(
        f"Cannot construct instance of target type {target_type}; create a custom converter for it"
    )
    frame.append_error(obj, exception)
    return ERROR_SENTINEL


def select_ann_from_union(obj: object, union: Annotation) -> Annotation:
    """
    Select the annotation from the union which matches the given object.

    Prefers the first member for which the whole object is valid, including items of
    collections. If there's none, e.g. since items need to be converted, selects the
    first one which matches the object itself.

    At this point this should always succeed; the object was previously confirmed to
    match the annotation.
    """
    assert union.is_union
    anns = [a for a in union.arg_annotations if a.check_instance(obj, recurse=False)]
    assert anns

    # only check items if needed since it can be expensive
    ann = anns[0]
    if len(anns) > 1:
        # recursion error: object contains itself, which is handled upon conversion
        with contextlib.suppress(RecursionError):
            ann = next((a for a in anns if a.check_instance(obj)), ann)

    return select_ann_from_union(obj, ann) if ann.is_union else ann


def _extract_value_item_anns(
    obj: Sized, ann: Annotation
) -> Annotation | tuple[Annotation, ...]:
    """
    Extract item annotations for each element in the collection.

    - Returns `Annotation` if the annotation applies to each item in obj
    - Returns `tuple[Annotation, ...]` if obj is a fixed-length tuple
    """
    if issubclass(ann.concrete_type, (str, bytes, bytearray)):
        # iterable, but not meant to be treated as a collection
        raise TypeError(f"Can't convert items of {ann}")
    elif issubclass(ann.concrete_type, tuple):
        source_args = extract_tuple_args(ann)
        if isinstance(source_args, tuple) and len(obj) != len(source_args):
            raise ValueError(
                f"Tuple length mismatch: expected {len(source_args)} from annotation {ann}, got {len(obj)}: {obj}"
            )
        return source_args
    else:
        # determine which collection type this is a subclass of
        collection_cls = next(
            (t for t in COLLECTION_TYPES if issubclass(ann.concrete_type, t)), None
        )
        # item type of other iterables is unknown
        return _extract_value_item_ann(ann, collection_cls) if collection_cls else ANY


def _extract_value_item_ann(ann: Annotation, base_cls: type) -> Annotation:
    """
    Extract item annotation for non-tuple value collection, or `Any` if not specified.
    """
    # handle special cases
    if issubclass(ann.concrete_type, Generator):
        return ann.arg_annotations[0] if len(ann.arg_annotations) else ANY
    if issubclass(ann.concrete_type, range):
        return Annotation(int)

    # extract item annotation from collection
    args = extract_args(ann.raw, base_cls)
    assert len(args) <= 1

    return _get_arg_ann(args[0]) if args else ANY


def _extract_mapping_item_ann(ann: Annotation) -> tuple[Annotation, Annotation]:
    """
    Extract item annotations as (key annotation, value annotation) for mapping
    collection, or `Any` if not specified.
    """
    if not issubclass(ann.concrete_type, dict):
        # item types of other mappings are unknown
        return ANY, ANY

    args = extract_args(ann.raw, dict)
    assert len(args) in {0, 2}

    return (_get_arg_ann(args[0]), _get_arg_ann(args[1])) if len(args) else (ANY, ANY)


def _get_arg_ann(arg: Any) -> Annotation:
    """
    Get annotation for type argument, or `Any` if it's an unresolved type variable
    without a bound.
    """
    if isinstance(arg, TypeVar) and arg.__bound__ is None:
        return ANY
    return Annotation(arg)
