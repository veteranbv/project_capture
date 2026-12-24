from importlib.resources import files


def test_type_checkers_find_the_types():
    # Without this file at the top, mypy rejects "from project_capture import ..." in other projects
    assert files("project_capture").joinpath("py.typed").is_file()
