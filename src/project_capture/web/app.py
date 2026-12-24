from datetime import datetime
from pathlib import Path
from typing import cast

import streamlit as st

from project_capture.core.capture import save_project_contents
from project_capture.core.config import (
    MAX_CONFIGS_PER_PROJECT,
    add_configuration,
    configurations_of,
    create_default_config,
    delete_configuration,
    load_config,
    save_config,
    update_configuration,
)
from project_capture.core.exceptions import ProjectSnapshotError
from project_capture.core.types import ProjectConfig, is_valid_project_config
from project_capture.core.utils import (
    configure_logging,
    full_path,
    get_output_path,
    sanitize_filename,
)

logger = configure_logging()


def main() -> None:
    st.set_page_config(page_title="Project Snapshot", layout="wide")
    st.title("Project Snapshot")

    # st.rerun() drops what the page shows, so a message for after it has to wait here
    if "message" in st.session_state:
        st.success(st.session_state.pop("message"))

    # Load configuration
    try:
        config = load_config()
    except ProjectSnapshotError as e:
        st.error(str(e))
        return

    # Directory selection
    root_directory = str(full_path(st.text_input("Project Directory", value=str(Path.cwd()))))
    if not Path(root_directory).is_dir():
        st.error("Invalid directory path")
        return

    # Get configurations for current directory
    matching_configs = configurations_of(config, root_directory)

    # Configuration management
    st.subheader("Configuration Management")

    col1, col2 = st.columns([2, 1])

    # The saved configuration that is selected. None while a new one is created.
    current: ProjectConfig | None = None
    selected = "Create New"
    action = "Create"

    with col1:
        if matching_configs:
            # Names can be equal, and Streamlit only tells options apart by their label
            options = [
                f"{number}. {c['project_name']} ({c['output_pattern']})"
                for number, c in enumerate(matching_configs, 1)
            ]
            options.append("Create New")
            last = st.session_state.get("last_config")
            selected = cast(
                str,
                st.selectbox(
                    "Select Configuration",
                    options=options,
                    index=matching_configs.index(last) if last in matching_configs else 0,
                ),
            )
            if selected != "Create New":
                current = matching_configs[options.index(selected)]
                # A new key sets it back to "Use" in another folder and after a deletion. If it
                # stayed at "Delete", a double click would delete the next configuration too.
                action = cast(
                    str,
                    st.radio(
                        "Action",
                        ["Use", "Edit", "Delete"],
                        horizontal=True,
                        key=f"{root_directory}: action for {len(matching_configs)}",
                    ),
                )
        else:
            st.info("No configurations found for this directory")

    # Configuration form
    if action in ["Create", "Edit"]:
        selected_config = current or create_default_config(root_directory)
        # Each configuration has its own form, or text that was not saved moves to the next one
        with st.form(f"{root_directory}: {selected}"):
            st.subheader(f"{'Create' if action == 'Create' else 'Edit'} Configuration")

            project_name = st.text_input(
                "Project Name",
                value=selected_config["project_name"],
            )
            output_pattern = st.text_input(
                "Output Pattern",
                value=selected_config["output_pattern"],
            )
            include_in_prompt = st.checkbox(
                "Include in AI prompt",
                value=selected_config["include_in_prompt"],
            )

            # Gitignore settings
            st.subheader("Gitignore Settings")
            use_local_gitignore = st.checkbox(
                "Use local .gitignore patterns (from current directory)",
                value=selected_config.get("use_local_gitignore", True),
            )
            use_project_gitignore = st.checkbox(
                "Use project .gitignore patterns (from target directory)",
                value=selected_config.get("use_project_gitignore", True),
            )

            ignore_patterns = st.text_area(
                "Custom ignore patterns, one per line as in a .gitignore file",
                value="\n".join(selected_config["ignore_patterns"]),
            )

            # Submit button for the form
            submit = st.form_submit_button("Save Configuration")

            if submit:
                # Keep the settings that this form does not show
                new_config = {
                    **selected_config,
                    "project_name": sanitize_filename(project_name),
                    "directory": root_directory,
                    "output_pattern": output_pattern,
                    "include_in_prompt": include_in_prompt,
                    "use_local_gitignore": use_local_gitignore,
                    "use_project_gitignore": use_project_gitignore,
                    "ignore_patterns": [p for p in ignore_patterns.split("\n") if p.strip()],
                    "last_used": datetime.now().strftime("%Y-%m-%d"),
                }
                if not is_valid_project_config(new_config):
                    raise ProjectSnapshotError("Configuration is not valid")

                message = "Configuration saved!"
                if current:
                    index = config["configurations"].index(current)
                    update_configuration(config, index, new_config)
                else:
                    if len(matching_configs) >= MAX_CONFIGS_PER_PROJECT:
                        message += f" It replaced the oldest of {MAX_CONFIGS_PER_PROJECT}."
                    add_configuration(config, new_config)

                save_config(config)
                st.session_state.last_config = new_config
                st.session_state.message = message
                st.rerun()

    elif current and action == "Delete" and st.button("Confirm Deletion"):
        delete_configuration(config, config["configurations"].index(current))
        save_config(config)
        st.session_state.message = "Configuration deleted!"
        st.rerun()

    # Main content area
    st.header("Generate Project Snapshot")

    col1, col2 = st.columns(2)

    with col1:
        st.subheader("Project Details")
        st.write(f"**Directory:** {root_directory}")
        if current:
            st.write(f"**Project Name:** {current['project_name']}")
            st.write(f"**Output Pattern:** {current['output_pattern']}")
            st.write(f"**Include in AI Prompt:** {'Yes' if current['include_in_prompt'] else 'No'}")
            st.write(
                f"**Use Local Gitignore:** {'Yes' if current['use_local_gitignore'] else 'No'}"
            )
            st.write(
                f"**Use Project Gitignore:** {'Yes' if current['use_project_gitignore'] else 'No'}"
            )
            if current["ignore_patterns"]:
                st.write("**Custom Ignore Patterns:**")
                st.code("\n".join(current["ignore_patterns"]), language=None)
        else:
            st.write("No configuration selected.")

    with col2:
        st.subheader("Actions")
        if st.button("Generate Snapshot", key="generate_button"):
            try:
                if not current:
                    st.error("Please select or create a configuration first.")
                    return

                # The configuration that was not used for the longest time is replaced first
                current["last_used"] = datetime.now().strftime("%Y-%m-%d")
                save_config(config)
                st.session_state.last_config = current

                output_path = get_output_path(current["project_name"], current["output_pattern"])
                with st.spinner("Generating snapshot..."):
                    result = save_project_contents(
                        Path(root_directory),
                        output_path,
                        current["project_name"],
                        current["include_in_prompt"],
                        current["ignore_patterns"],
                        current["use_local_gitignore"],
                        current["use_project_gitignore"],
                        current.get("use_parallel_processing", True),
                        None,  # Use default max_workers
                        current.get("check_binary_content", True),
                    )

                st.success(
                    f"Snapshot generated! Processed: {result['processed']}, Skipped: {result['skipped']}"
                )
                st.write("Saved to:")
                st.code(str(output_path), language=None)  # Has a button to copy it
                if result["errors"]:
                    st.warning("Some errors occurred:")
                    st.code("\n".join(result["errors"]), language=None)

            except Exception as e:
                st.error(f"Error generating snapshot: {e!s}")
                logger.exception("Error in snapshot generation")


if __name__ == "__main__":
    main()
