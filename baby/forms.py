from django import forms
from django.contrib.auth import get_user_model
from django.utils import timezone

from .models import Caregiver, Child


class ChildForm(forms.ModelForm):
    class Meta:
        model = Child
        fields = ["name", "birth_date", "sex"]
        widgets = {"birth_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}
        help_texts = {"sex": "Needed for the WHO growth curves."}

    def clean_birth_date(self):
        day = self.cleaned_data["birth_date"]
        if day > timezone.localdate():
            raise forms.ValidationError("The birth date cannot be in the future.")
        return day


class CaregiverForm(forms.Form):
    username = forms.CharField(label="Username or email", max_length=254)
    role = forms.ChoiceField(choices=Caregiver.Role.choices)

    def __init__(self, *args, child, **kwargs):
        super().__init__(*args, **kwargs)
        self.child = child

    def clean(self):
        data = super().clean()
        users = get_user_model().objects
        name = data.get("username", "").strip()
        user = users.filter(username__iexact=name).first() or users.filter(email__iexact=name).first()
        if user is None:
            raise forms.ValidationError("No account found. Ask them to sign up on the site first.")
        if Caregiver.objects.filter(child=self.child, user=user).exists():
            raise forms.ValidationError("This person already has access.")
        data["user"] = user
        return data
