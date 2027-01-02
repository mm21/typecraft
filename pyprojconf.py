from pyprojkit import (
    GitHubConfig,
    PreflightWorkflowConfig,
    ProjectConfig,
    PythonVersions,
    ReleaseWorkflowConfig,
    RequiresPython,
    create_recommended_tools,
)

config = ProjectConfig(
    packages="typecraft",
    description="Annotation-native toolkit for type inspection, validation, and data modeling",
    requires_python=RequiresPython((3, 12)),
    pinned_python=PythonVersions(3, (12, 14)),
    tools=create_recommended_tools(),
    typed=True,
    python_version_file=True,
    uv_build_backend=True,
    github=GitHubConfig(
        repo="mm21/typecraft",
        preflight_workflow=PreflightWorkflowConfig(),
        release_workflow=ReleaseWorkflowConfig(),
    ),
    process_readme=True,
)
