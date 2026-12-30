"""Domain errors raised by the banking service layer.

Views and the voice assistant translate these into user-facing messages; no
view performs financial writes directly.
"""


class BankingError(Exception):
    """Base class for expected, safe-to-display banking errors."""

    code = 'banking_error'

    def __init__(self, message, *, details=None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


class ValidationError(BankingError):
    code = 'validation_error'


class InsufficientFunds(BankingError):
    code = 'insufficient_funds'


class LimitExceeded(BankingError):
    code = 'limit_exceeded'


class UnknownBeneficiary(BankingError):
    code = 'unknown_beneficiary'


class AmbiguousBeneficiary(BankingError):
    code = 'ambiguous_beneficiary'

    def __init__(self, message, candidates):
        super().__init__(message, details={'candidates': candidates})
        self.candidates = candidates


class AccountNotAvailable(BankingError):
    code = 'account_not_available'


class InvalidTransactionState(BankingError):
    code = 'invalid_transaction_state'


class DuplicateRequest(BankingError):
    code = 'duplicate_request'
