from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend


class EmailOrUsernameBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None:
            username = kwargs.get("email")
        if not username or password is None:
            return None

        user_model = get_user_model()
        if "@" in username:
            matches = user_model._default_manager.filter(email__iexact=username)
            if matches.count() == 1:
                user = matches.first()
                if user.check_password(password) and self.user_can_authenticate(user):
                    return user
                return None
            if matches.count() > 1:
                return None

        return super().authenticate(request, username=username, password=password, **kwargs)
