# Sandbox SSH keys

`harness_ed25519` and `noc_ed25519` are real ed25519 private keys, and they are
committed on purpose. They are minted for this world, installed as
`authorized_keys` only inside its containers, and trusted by nothing outside the
compose network, which is `internal: true` on every segment. Their public halves
are self-labelled `harness test-only key` and `noc test-only key`.

They exist in the repository so a cold checkout boots a working world with no
key-generation step, which is what keeps episodes reproducible.

Secret scanners flag any `BEGIN OPENSSH PRIVATE KEY` block, so expect these two
to be reported. Rotate them freely; nothing outside this directory pins them.
