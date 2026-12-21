|logo| Coconut
==============

..
    <insert toctree here>

.. |logo| image:: https://github.com/evhub/coconut/raw/gh-pages/favicon-32x32.png

.. image:: https://opencollective.com/coconut/backers/badge.svg
    :alt: Backers on Open Collective
    :target: #backers
.. image:: https://opencollective.com/coconut/sponsors/badge.svg
    :alt: Sponsors on Open Collective
    :target: #sponsors
.. image:: https://badges.gitter.im/evhub/coconut.svg
    :alt: Join the chat at https://gitter.im/evhub/coconut
    :target: https://gitter.im/evhub/coconut?utm_source=badge&utm_medium=badge&utm_campaign=pr-badge&utm_content=badge

Coconut (`coconut-lang.org`__) is a **functional programming language** that **compiles to Python**. Since **all valid Python is valid Coconut**, Coconut is a strict extension of Python_ meant to bring modern functional programming features to Python.

__ Coconut_
.. _Coconut: http://coconut-lang.org/

**Coconut code runs the same on any Python version**, meaning that even if you just use Coconut to write pure Python, you no longer have to worry about any core Python version differences: Coconut can backport almost all modern Python features as far back as Python 2.6.

Coconut was first released in 2015 and continues to be maintained over 10 years later. In the age of `Claude Code`_, Coconut's design philosophy is to ensure that, when Claude writes Coconut, it is beautiful and elegant, with features such as ``--pure`` mode to enforce strong functional programming norms on AI-written Coconut.

.. _Claude Code: https://claude.ai/code

Coconut is developed on GitHub_ and hosted on PyPI_. Installing Coconut is as easy as opening a command prompt and entering::

    pip install coconut

To help you get started, check out these links for more information about Coconut:

- Tutorial_: If you're new to Coconut, a good place to start is Coconut's **tutorial**.
- Documentation_: If you're looking for info about a specific feature, check out Coconut's **documentation**.
- `Online Interpreter`_: If you want to try Coconut in your browser, check out Coconut's **online interpreter**.
- `Editor Support`_: If you want **editor support** for Coconut (errors as you type, hover, completions, go to definition, and formatting), install Coconut's VS Code extension or Sublime Text package, or set up ``coconut --lsp`` (after installing ``coconut[lsp]``) as the language server for ``.coco`` files in any other editor.
- `AI Guide`_: If you're using an AI coding assistant, point it to Coconut's condensed **guide for AI assistants** (also available by running ``coconut --ai-docs``).
- `Claude Code Plugin`_: If you're using Claude Code, install Coconut's **plugin** (which gives Claude Coconut's language server, tools for checking and compiling Coconut, and the guide above) by installing ``coconut[lsp]`` and then running ``/plugin install coconut --marketplace evhub/coconut`` in Claude Code.
- FAQ_: If you have general questions about Coconut—like who Coconut is built for and whether or not you should use it—Coconut's frequently asked questions are often the best place to start.
- `Create a New Issue <https://github.com/evhub/coconut/issues/new>`_: If you're having a problem with Coconut, creating a new issue detailing the problem will allow it to be addressed as soon as possible. Creating a new issue is also absolutely welcome as a way to ask any questions you might have about Coconut.
- Releases_: Want to know what's been added in recent Coconut versions? Check out the release log for all the new features and fixes.

.. _Python: https://www.python.org/
.. _PyPI: https://pypi.python.org/pypi/coconut
.. _Tutorial: http://coconut.readthedocs.io/en/latest/HELP.html
.. _Documentation: http://coconut.readthedocs.io/en/latest/DOCS.html
.. _`Online Interpreter`: https://cs121-team-panda.github.io/coconut-interpreter
.. _FAQ: http://coconut.readthedocs.io/en/latest/FAQ.html
.. _`Editor Support`: http://coconut.readthedocs.io/en/latest/DOCS.html#language-server
.. _`AI Guide`: http://coconut.readthedocs.io/en/latest/llms.txt
.. _`Claude Code Plugin`: http://coconut.readthedocs.io/en/latest/DOCS.html#ai-coding-assistant-support
.. _GitHub: https://github.com/evhub/coconut
.. _Releases: https://github.com/evhub/coconut/releases

Credits
+++++++

Contributors
------------

This project exists thanks to all the people who contribute! `Become a contributor`__.

.. image:: https://opencollective.com/coconut/contributors.svg?width=890&button=false
    :target: https://github.com/evhub/coconut/graphs/contributors

__ Contributor_
.. _Contributor: http://coconut.readthedocs.io/en/develop/CONTRIBUTING.html

Backers
-------

Thank you to all our backers! `Become a backer`__.

.. image:: https://opencollective.com/coconut/backers.svg?width=890
    :target: https://opencollective.com/coconut#backers

__ Backer_
.. _Backer: https://opencollective.com/coconut#backer

Sponsors
--------

Support Coconut by becoming a sponsor. Your logo will show up here with a link to your website. `Become a sponsor`__.

.. image:: https://opencollective.com/XX/sponsor/0/avatar.svg
    :target: https://opencollective.com/coconut/sponsor/0/website

__ Sponsor_
.. _Sponsor: https://opencollective.com/coconut#sponsor
