"""Authentication backend allowing login by email, username or profile name."""

from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.db.models import Q


class EmailNameOrUsernameBackend(ModelBackend):
    """Authenticate against Django's auth.User using Django's password hasher.

    The login form historically accepted the customer's *name*.  We keep that
    behaviour where the profile name is unambiguous, and also accept the email
    address or Django username.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        UserModel = get_user_model()
        identifier = (username or kwargs.get('email') or '').strip()
        if not identifier or password is None:
            return None

        users = list(
            UserModel._default_manager.filter(
                Q(username__iexact=identifier) | Q(email__iexact=identifier)
            )[:3]
        )

        if not users:
            # Fall back to a unique profile name (legacy login form).
            from .models import RegisteredUser

            profiles = list(
                RegisteredUser.objects.select_related('auth_user')
                .filter(name__iexact=identifier, auth_user__isnull=False)[:3]
            )
            if len(profiles) == 1 and profiles[0].auth_user:
                users = [profiles[0].auth_user]

        for user in users:
            if user.check_password(password) and self.user_can_authenticate(user):
                return user

        if not users:
            # Equalise timing for unknown users.
            UserModel().set_password(password)
        return None
