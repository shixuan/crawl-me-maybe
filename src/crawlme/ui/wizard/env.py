from crawlme.ui.install import extras_for, install, source_options

from .ui import choose, option, section


def install_env() -> list[str]:
    available = source_options()
    section("Optional sources")
    print("Web pages are included. Select any extras below. Shared tools are installed once.")
    options = {str(i): name for i, name in enumerate(available, start=1)}
    for number, name in options.items():
        components = ", ".join(available[name]["components"])
        option(number, f"{available[name]['label']} (installs {components})")
    selected = choose("Select sources by number, separated by commas or spaces", options, multiple=True)
    sources = [options[number] for number in selected]
    install(extras_for(sources))
    return sources
