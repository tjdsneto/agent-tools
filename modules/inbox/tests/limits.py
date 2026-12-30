"""How long a test waits for something that should come at once, such as an answer from its own server."""

# Long, because the test machine often runs several agents at once and an answer can then take many
# seconds. It costs nothing when the answer comes: only a test that hangs waits this long.
PATIENCE = 60
