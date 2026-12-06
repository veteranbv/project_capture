from datetime import datetime
from pathlib import Path
from typing import cast

import streamlit as st

from project_capture.core.capture import save_project_contents
from project_capture.core.config import (
    MAX_CONFIGS_PER_PROJECT,
    add_configuration,
    create_default_config,
    delete_configuration,
    load_config,
    save_config,
    update_configuration,
)
from project_capture.core.exceptions import ProjectSnapshotError
from project_capture.core.types import is_valid_project_config
from project_capture.core.utils import configure_logging, copy_to_clipboard, sanitize_filename

logger = configure_logging()


def main() -> None:
    st.set_page_config(page_title="Project Snapshot", layout="wide")
    st.title("Project Snapshot")

    # Load configuration
    config = load_config()

    # Directory selection
    root_directory = st.text_input("Project Directory", value=str(Path.cwd()))
    if not Path(root_directory).is_dir():
        st.error("Invalid directory path")
        return

    # Get configurations for current directory
    matching_configs = [
        c for c in config["configurations"] if c["directory"] == root_directory
    ]

    # Configuration management
    st.subheader("Configuration Management")

    col1, col2 = st.columns([2, 1])

    with col1:
        if matching_configs:
            config_names = [c["project_name"] for c in matching_configs]
            config_names.append("Create New")
            selected_index = (
                0
                if "selected_config" not in st.session_state
                else config_names.index(st.session_state.selected_config["project_name"])
            )
            selected_name = cast(
                str,
                st.selectbox(
                    "Select Configuration",
                    options=config_names,
                    index=selected_index,
                ),
            )

            if selected_name == "Create New":
                action = "Create"
                selected_config = create_default_config(root_directory)
            else:
                selected_config = next(
                    c for c in matching_configs if c["project_name"] == selected_name
                )
                action = cast(str, st.radio("Action", ["Use", "Edit", "Delete"], horizontal=True))
        else:
            st.info("No configurations found for this directory")
            action = "Create"
            selected_config = create_default_config(root_directory)

    # Configuration form
    if action in ["Create", "Edit"]:
        with st.form("config_form"):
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

            # Ignore patterns management
            st.subheader("Custom Ignore Patterns")
            ignore_patterns = selected_config.get("ignore_patterns", [])

            # Display current patterns
            if ignore_patterns:
                st.write("Current patterns:")
                for i, pattern in enumerate(ignore_patterns):
                    st.text(f"{i+1}. {pattern}")

            # Add new pattern in the form
            new_pattern = st.text_input("New pattern to add", key="new_pattern")
            
            # Add button to handle adding a pattern when submit is clicked
            if "temp_patterns" not in st.session_state:
                st.session_state.temp_patterns = ignore_patterns.copy()
                
            # Add a placeholder for managing patterns
            patterns_to_remove = []
            if ignore_patterns:
                st.write("Select patterns to remove:")
                for i, pattern in enumerate(ignore_patterns):
                    if st.checkbox(pattern, key=f"remove_pattern_{i}"):
                        patterns_to_remove.append(i)
                    
            # Submit button for the form
            submit = st.form_submit_button("Save Configuration")
            
            if submit:
                # Process pattern changes first
                # Add new pattern if provided
                updated_patterns = ignore_patterns.copy()
                if new_pattern and new_pattern not in updated_patterns:
                    updated_patterns.append(new_pattern)
                
                # Remove selected patterns in reverse order to maintain indices
                for i in sorted(patterns_to_remove, reverse=True):
                    updated_patterns.pop(i)
                
                # Create the new configuration
                new_config = {
                    "project_name": sanitize_filename(project_name),
                    "directory": root_directory,
                    "output_pattern": output_pattern,
                    "include_in_prompt": include_in_prompt,
                    "use_local_gitignore": use_local_gitignore,
                    "use_project_gitignore": use_project_gitignore,
                    "ignore_patterns": updated_patterns,
                    "last_used": datetime.now().strftime("%Y-%m-%d"),
                }
                if not is_valid_project_config(new_config):
                    raise ProjectSnapshotError("Configuration is not valid")

                if action == "Edit":
                    index = config["configurations"].index(selected_config)
                    update_configuration(config, index, new_config)
                else:
                    matching = [
                        c
                        for c in config["configurations"]
                        if c["directory"] == root_directory
                    ]
                    if len(matching) >= MAX_CONFIGS_PER_PROJECT:
                        st.warning(
                            f"Maximum configurations ({MAX_CONFIGS_PER_PROJECT}) reached. Replacing oldest."
                        )
                    add_configuration(config, new_config)

                save_config(config)
                st.success("Configuration saved!")
                st.session_state.selected_config = new_config
                st.rerun()

    elif action == "Delete" and st.button("Confirm Deletion"):
        delete_configuration(config, config["configurations"].index(selected_config))
        save_config(config)
        st.session_state.pop("selected_config", None)
        st.success("Configuration deleted!")
        st.rerun()

    # Main content area
    st.header("Generate Project Snapshot")

    col1, col2 = st.columns(2)

    with col1:
        st.subheader("Project Details")
        st.write(f"**Directory:** {root_directory}")
        if "selected_config" in st.session_state:
            selected_config = st.session_state.selected_config
            st.write(f"**Project Name:** {selected_config['project_name']}")
            st.write(f"**Output Pattern:** {selected_config['output_pattern']}")
            st.write(
                f"**Include in AI Prompt:** {'Yes' if selected_config['include_in_prompt'] else 'No'}"
            )
            st.write(
                f"**Use Local Gitignore:** {'Yes' if selected_config.get('use_local_gitignore', True) else 'No'}"
            )
            st.write(
                f"**Use Project Gitignore:** {'Yes' if selected_config.get('use_project_gitignore', True) else 'No'}"
            )
            if selected_config.get("ignore_patterns"):
                st.write("**Custom Ignore Patterns:**")
                for pattern in selected_config["ignore_patterns"]:
                    st.write(f"- {pattern}")
        else:
            st.write("No configuration selected.")

    with col2:
        st.subheader("Actions")
        if st.button("Generate Snapshot", key="generate_button"):
            try:
                if "selected_config" not in st.session_state:
                    st.error("Please select or create a configuration first.")
                    return

                current_config = st.session_state.selected_config
                output_filename = current_config["output_pattern"].format(
                    time=datetime.now().strftime("%Y-%m-%d-%H%M%S")
                )
                output_path = (
                    Path(__file__).resolve().parent
                    / "output"
                    / current_config["project_name"]
                    / output_filename
                )

                with st.spinner("Generating snapshot..."):
                    result = save_project_contents(
                        Path(root_directory),
                        output_path,
                        current_config["project_name"],
                        current_config["include_in_prompt"],
                        current_config.get("ignore_patterns", []),
                        current_config.get("use_local_gitignore", True),
                        current_config.get("use_project_gitignore", True),
                        current_config.get("use_parallel_processing", True),
                        None,  # Use default max_workers
                        current_config.get("check_binary_content", True),
                    )

                st.success(
                    f"Snapshot generated! Processed: {result['processed']}, Skipped: {result['skipped']}"
                )
                if result["errors"]:
                    st.warning("Some errors occurred:")
                    for error in result["errors"]:
                        st.write(f"- {error}")

                if st.button("Copy Output Path"):
                    copy_to_clipboard(str(output_path))
                    st.info("Path copied to clipboard!")

            except Exception as e:
                st.error(f"Error generating snapshot: {e!s}")
                logger.exception("Error in snapshot generation")


if __name__ == "__main__":
    main()
