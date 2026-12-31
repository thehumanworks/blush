"""Apply the schema advertised by the exact binary under test to real replies."""
from importlib.util import find_spec


def validator(document):
    assert document["x-blush-result-version"] == 1
    # The Nix development shell carries the full validator. Native Mac
    # builds can also run with only Python's standard library.
    validators = {}
    if find_spec("jsonschema"):
        from jsonschema import Draft202012Validator
        Draft202012Validator.check_schema(document)
        for name in document["$defs"]:
            validators[name] = Draft202012Validator(document | {"$ref": "#/$defs/" + name})

    def check(reply, name="report"):
        spec = document["$defs"][name]
        # Consumers allow additive changes. This build must document them.
        assert set(spec["required"]) <= reply.keys() <= spec["properties"].keys(), (name, reply.keys())
        if validators:
            validators[name].validate(reply)
        if name == "report":
            check(reply["out"], "stdout")
            check(reply["err"], "stderr")
            if reply["outcome"] is not None:
                check(reply["outcome"], "outcome")
        return reply

    return check
