"""Ordered required procedure forms. No source names or runtime guesses."""

# (fragment roles, explicit arguments) -> canonical transfer family.
REQUIRED_FORMS = {
    (('name', 'selector'), False): 'call-form',
    (('name', 'private-int'), False): 'call-form',
    (('name', 'offset'), False): 'call-form',
    (('name', 'args', 'name'), True): 'call-form',
    (('name', 'args'), True): 'call-form',
    (('callback',), True): 'call-form',
}
# Runtime inputs are not closed literal domains. Empty numeric envelopes still
# execute CALLFORM, which performs the required lookup before reading arguments.
LIVE_REQUIRED = {
    ('parameter-int', ()): 'call-form',
    ('shared-int', ('private-text',)): 'call-form-args',
    ('parameter-text', ('indexed-text',)): 'call-form-args',
}
OFFSET_BANKS = frozenset({'FLAG', 'TFLAG'})
CALLBACK_ARITIES = frozenset({1, 2})

# Only literal-fed ARGS:0 suffixes have a finite procedure domain.
SUFFIX_ACTUALS = ('RESULT', 'ARG')
