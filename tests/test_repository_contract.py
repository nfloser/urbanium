from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_architecture_baseline_documents_exist() -> None:
    required = [
        "docs/index.md",
        "docs/architecture/overview.md",
        "docs/adr/0001-modular-monorepo.md",
        "docs/adr/0002-city-adapter-boundary.md",
        "docs/adr/0003-semantic-layer.md",
        "docs/concepts/capabilities.md",
        "docs/cities/add-a-city.md",
        "docs/cities/reference-deployments.md",
        "docs/research/reference-architectures.md",
        "docs/research/source-landscape.md",
        "docs/development/roadmap.md",
    ]
    missing = [path for path in required if not (ROOT / path).is_file()]
    assert not missing, f"missing required architecture documents: {missing}"


def test_readme_states_platform_boundary() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8").lower()
    assert "not as a dashboard application" in readme
    assert "berlin and mainz are the first reference deployments" in readme


def test_published_demo_is_built_from_live_sources_only() -> None:
    workflow = (ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")

    assert "urbanium-twin build --out _site/data" in workflow
    assert "--replay" not in workflow
    assert "sample_recording" not in workflow


def test_package_version_matches_the_changelog() -> None:
    import tomllib

    import urbanium

    root = Path(__file__).resolve().parents[1]
    version = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "version"
    ]
    assert urbanium.__version__ == version
    assert f"## [{version}]" in (root / "CHANGELOG.md").read_text(encoding="utf-8")
