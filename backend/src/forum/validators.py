from django.core.validators import MaxLengthValidator, MinLengthValidator, RegexValidator


USERNAME_MIN_LENGTH = 3
USERNAME_MAX_LENGTH = 20
USERNAME_REGEX = rf"[A-Za-z0-9._\-]{{{USERNAME_MIN_LENGTH},{USERNAME_MAX_LENGTH}}}"


username_validators = [
    RegexValidator(
        regex=rf"^{USERNAME_REGEX}$",
        message="Username can only contain letters, numbers, dots, dashes and underscores.",
    ),
    MinLengthValidator(USERNAME_MIN_LENGTH, f"Username must be at least {USERNAME_MIN_LENGTH} characters long."),
    MaxLengthValidator(USERNAME_MAX_LENGTH, f"Username must be at most {USERNAME_MAX_LENGTH} characters long."),
]
