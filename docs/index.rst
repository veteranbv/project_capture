.. Project Capture documentation master file

Welcome to Project Capture's documentation!
===========================================

.. toctree::
   :maxdepth: 2
   :caption: Contents:

   getting-started
   architecture/overview
   guides/migration
   guides/coding-standards
   api/index
   contributing
   changelog

Project Capture is an AI-ready project snapshot tool that captures your codebase
in formats optimized for Large Language Models (LLMs). It provides both CLI and
web interfaces, supports parallel processing, and offers flexible configuration
options.

Key Features
------------

* 🧠 **AI-Ready**: Captures project contents in formats optimized for AI/LLM consumption
* 🎨 **Modern UI**: Intuitive web interface using Streamlit and CLI with Rich
* 📁 **Smart Filtering**: Granular control over gitignore patterns and custom rules
* 🚀 **Performance**: Parallel processing and memory-efficient streaming
* 💾 **Multiple Formats**: Support for Markdown, JSON, and more (coming soon)
* 🔧 **Configurable**: Project-specific configurations with templates

Quick Start
-----------

Install Project Capture from its repository::

    git clone https://github.com/veteranbv/project_capture.git
    cd project_capture
    pip install -e .

Run the CLI::

    project-capture

Or launch the web interface::

    streamlit run src/project_capture/web/app.py

Indices and tables
==================

* :ref:`genindex`
* :ref:`modindex`
* :ref:`search`
