import rag_platform


def test_root_package_imports() -> None:
    assert rag_platform.__name__ == "rag_platform"
