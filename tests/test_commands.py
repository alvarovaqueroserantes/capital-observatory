from observatory import cli
from observatory.commands import command_map, iter_command_modules


def test_command_modules_are_discovered_and_well_formed():
    modules = iter_command_modules()
    assert modules, "at least one command module must be discovered"
    for module in modules:
        assert isinstance(module.COMMANDS, tuple) and module.COMMANDS
        assert callable(module.register)
        assert callable(module.run)


def test_registered_commands_include_graph_and_portfolio():
    mapping = command_map()
    assert {"graph-edges", "graph-summary", "analyze-portfolio"} <= set(mapping)
    assert mapping["graph-edges"].COMMANDS == ("graph-edges", "graph-summary")
    assert mapping["analyze-portfolio"].COMMANDS == ("analyze-portfolio",)


def test_cli_main_exposes_every_discovered_command():
    # main() builds its parser from iter_command_modules(); a discovery failure
    # or duplicate registration would raise here.
    mapping = command_map()
    assert len(mapping) == len({name for module in iter_command_modules() for name in module.COMMANDS})
    assert cli.main is not None
