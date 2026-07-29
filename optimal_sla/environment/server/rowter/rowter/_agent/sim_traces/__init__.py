"""Generic scripted traces owned by the agent package.

These traces exercise `ScriptedChatModel` and `make_sim_agent` without
embedding a product, customer, or domain corpus into the generic agent layer.
Domain-specific runtime simulations should live with their owning package and
be passed through the explicit `fixture_package` argument.
"""
