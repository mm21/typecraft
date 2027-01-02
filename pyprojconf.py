from dataclasses import replace

from pyprojkit import (
    DocsWorkflowConfig,
    GitHubConfig,
    PreflightWorkflowConfig,
    ProjectConfig,
    PythonVersions,
    ReleaseWorkflowConfig,
    RequiresPython,
    SphinxConfig,
    create_recommended_tools,
)

config = ProjectConfig(
    packages="typecraft",
    description="Annotation-native toolkit for type inspection, validation, and data modeling",
    requires_python=RequiresPython((3, 12)),
    pinned_python=PythonVersions(3, (12, 14)),
    tools=replace(
        create_recommended_tools(),
        sphinx=SphinxConfig.create_recommended(),
    ),
    typed=True,
    python_version_file=True,
    uv_build_backend=True,
    github=GitHubConfig(
        repo="mm21/typecraft",
        preflight_workflow=PreflightWorkflowConfig(),
        release_workflow=ReleaseWorkflowConfig(),
        docs_workflow=DocsWorkflowConfig(),
    ),
    process_readme=True,
)
