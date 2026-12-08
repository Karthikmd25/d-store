
import re

from django import forms
from django.contrib.auth.models import User
from django.contrib.auth.forms import UserCreationForm

from .models import Order, CustomerProfile, DeliveryAddress
from .payments import is_configured


# --------------------------------------------------
# CHECKOUT FORM
# --------------------------------------------------

class CheckoutForm(forms.ModelForm):

    saved_address = forms.ModelChoiceField(
        queryset=DeliveryAddress.objects.none(),
        required=False,
        label="Select Saved Delivery Address",
        empty_label="-- Enter a new address manually --"
    )

    class Meta:
        model = Order

        fields = [
            "saved_address",
            "name",
            "phone",
            "address",
            "city",
            "state",
            "pincode",
            "payment_method",
        ]

        widgets = {
            "name": forms.TextInput(attrs={
                "placeholder": "Enter your full name",
                "autocomplete": "name",
            }),

            "phone": forms.TextInput(attrs={
                "placeholder": "Enter 10-digit mobile number",
                "type": "tel",
                "inputmode": "tel",
                "maxlength": "15",
                "autocomplete": "tel",
            }),

            "address": forms.Textarea(attrs={
                "rows": 2,
                "placeholder": "Enter your complete delivery address",
                "autocomplete": "street-address",
            }),

            "city": forms.TextInput(attrs={
                "placeholder": "Enter your city",
                "autocomplete": "address-level2",
            }),

            "state": forms.TextInput(attrs={
                "placeholder": "Enter your state",
                "autocomplete": "address-level1",
            }),

            "pincode": forms.TextInput(attrs={
                "placeholder": "Enter 6-digit PIN code",
                "inputmode": "numeric",
                "maxlength": "6",
                "minlength": "6",
                "pattern": "[0-9]{6}",
                "autocomplete": "postal-code",
            }),

            "payment_method": forms.RadioSelect(),
        }

    def __init__(self, *args, user=None, **kwargs):

        super().__init__(*args, **kwargs)

        # Show only addresses belonging to the logged-in customer.
        if user and user.is_authenticated:

            self.fields["saved_address"].queryset = (
                DeliveryAddress.objects.filter(user=user)
            )

        # Manual entry is selected by default.
        self.fields["saved_address"].initial = None

        # Required fields and custom messages.
        required_messages = {
            "name": "Please enter your full name.",
            "phone": "Please enter your mobile number.",
            "address": "Please enter your complete delivery address.",
            "city": "Please enter your city.",
            "state": "Please enter your state.",
            "pincode": "Please enter your 6-digit PIN code.",
            "payment_method": "Please select a payment method.",
        }

        for field_name, message in required_messages.items():

            self.fields[field_name].required = True
            self.fields[field_name].error_messages["required"] = message

        # Configure payment methods.
        if is_configured():

            if not self.is_bound:
                self.initial["payment_method"] = "RZP"

        else:

            field = self.fields["payment_method"]

            field.choices = [
                choice for choice in field.choices
                if choice[0] != "RZP"
            ]

    def clean_name(self):

        name = (self.cleaned_data.get("name") or "").strip()

        if not name:
            raise forms.ValidationError(
                "Please enter your full name."
            )

        return name

    def clean_phone(self):

        phone = self.cleaned_data.get("phone") or ""

        phone = re.sub(r"[\s-]", "", phone)

        phone = re.sub(
            r"^(?:\+91|91)(?=\d{10}$)",
            "",
            phone
        )

        if not re.fullmatch(r"[6-9]\d{9}", phone):
            raise forms.ValidationError(
                "Please enter a valid 10-digit Indian mobile number."
            )

        return phone

    def clean_address(self):

        address = (self.cleaned_data.get("address") or "").strip()

        if not address:
            raise forms.ValidationError(
                "Please enter your complete delivery address."
            )

        return address

    def clean_city(self):

        city = (self.cleaned_data.get("city") or "").strip()

        if not city:
            raise forms.ValidationError(
                "Please enter your city."
            )

        return city

    def clean_state(self):

        state = (self.cleaned_data.get("state") or "").strip()

        if not state:
            raise forms.ValidationError(
                "Please enter your state."
            )

        return state

    def clean_pincode(self):

        pincode = (self.cleaned_data.get("pincode") or "").strip()

        if not re.fullmatch(r"\d{6}", pincode):
            raise forms.ValidationError(
                "Please enter a valid 6-digit PIN code."
            )

        return pincode


# --------------------------------------------------
# CUSTOMER REGISTRATION FORM
# --------------------------------------------------

class CustomerRegistrationForm(UserCreationForm):

    first_name = forms.CharField(
        max_length=150,
        required=True,
        label="Full Name",
        widget=forms.TextInput(attrs={
            "autocomplete": "name",
            "placeholder": "Enter your full name",
        })
    )

    email = forms.EmailField(
        required=True,
        label="Email Address",
        widget=forms.EmailInput(attrs={
            "autocomplete": "email",
            "placeholder": "Enter your email address",
        })
    )

    phone = forms.CharField(
        max_length=15,
        required=True,
        label="Mobile Number",
        widget=forms.TextInput(attrs={
            "autocomplete": "tel",
            "placeholder": "Enter your 10-digit mobile number",
        })
    )

    class Meta:
        model = User

        fields = [
            "first_name",
            "username",
            "email",
            "phone",
            "password1",
            "password2",
        ]

    def __init__(self, *args, **kwargs):

        super().__init__(*args, **kwargs)

        self.fields["username"].widget.attrs.update({
            "autocomplete": "username",
            "placeholder": "Choose a username",
        })

        self.fields["password1"].widget.attrs.update({
            "autocomplete": "new-password",
            "placeholder": "Create a password",
        })

        self.fields["password2"].widget.attrs.update({
            "autocomplete": "new-password",
            "placeholder": "Confirm your password",
        })

    def clean_email(self):

        email = self.cleaned_data["email"].lower()

        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError(
                "This email address is already registered."
            )

        return email

    def clean_phone(self):

        phone = re.sub(
            r"[\s-]",
            "",
            self.cleaned_data["phone"]
        )

        phone = re.sub(
            r"^(?:\+91|91)(?=\d{10}$)",
            "",
            phone
        )

        if not re.fullmatch(r"[6-9]\d{9}", phone):
            raise forms.ValidationError(
                "Enter a valid 10-digit mobile number."
            )

        return phone

    def save(self, commit=True):

        user = super().save(commit=False)

        user.email = self.cleaned_data["email"]
        user.first_name = self.cleaned_data["first_name"]

        if commit:

            user.save()

            CustomerProfile.objects.create(
                user=user,
                phone=self.cleaned_data["phone"]
            )

        return user


# --------------------------------------------------
# DELIVERY ADDRESS FORM
# --------------------------------------------------

class DeliveryAddressForm(forms.ModelForm):

    class Meta:
        model = DeliveryAddress

        fields = [
            "address_type",
            "full_name",
            "phone",
            "address_line",
            "landmark",
            "area",
            "city",
            "state",
            "pincode",
            "latitude",
            "longitude",
            "is_default",
        ]

        widgets = {
            "address_type": forms.Select(),

            "latitude": forms.HiddenInput(),

            "longitude": forms.HiddenInput(),

            "full_name": forms.TextInput(attrs={
                "placeholder": "Enter receiver's full name"
            }),

            "phone": forms.TextInput(attrs={
                "placeholder": "Enter 10-digit mobile number",
                "type": "tel",
                "inputmode": "tel",
                "maxlength": "15",
            }),

            "address_line": forms.Textarea(attrs={
                "rows": 2,
                "placeholder": "House number, building and street"
            }),

            "landmark": forms.TextInput(attrs={
                "placeholder": "Nearby landmark (optional)"
            }),

            "area": forms.TextInput(attrs={
                "placeholder": "Enter area or locality"
            }),

            "city": forms.TextInput(attrs={
                "placeholder": "Enter city"
            }),

            "state": forms.TextInput(attrs={
                "placeholder": "Enter state"
            }),

            "pincode": forms.TextInput(attrs={
                "placeholder": "Enter 6-digit PIN code",
                "inputmode": "numeric",
                "maxlength": "6",
            }),
        }

    def clean_phone(self):

        phone = re.sub(
            r"[\s-]",
            "",
            self.cleaned_data.get("phone", "")
        )

        phone = re.sub(
            r"^(?:\+91|91)(?=\d{10}$)",
            "",
            phone
        )

        if not re.fullmatch(r"[6-9]\d{9}", phone):
            raise forms.ValidationError(
                "Enter a valid 10-digit Indian mobile number."
            )

        return phone

    def clean_pincode(self):

        pincode = (
            self.cleaned_data.get("pincode", "") or ""
        ).strip()

        if not re.fullmatch(r"\d{6}", pincode):
            raise forms.ValidationError(
                "Enter a valid 6-digit PIN code."
            )

        return pincode


# --------------------------------------------------
# CUSTOMER PROFILE EDIT FORM
# --------------------------------------------------

class CustomerProfileEditForm(forms.ModelForm):

    first_name = forms.CharField(
        max_length=150,
        required=True,
        label="First Name",
        widget=forms.TextInput(attrs={
            "placeholder": "Enter your first name",
            "autocomplete": "given-name",
        })
    )

    last_name = forms.CharField(
        max_length=150,
        required=False,
        label="Last Name",
        widget=forms.TextInput(attrs={
            "placeholder": "Enter your last name",
            "autocomplete": "family-name",
        })
    )

    email = forms.EmailField(
        required=True,
        label="Email Address",
        widget=forms.EmailInput(attrs={
            "placeholder": "Enter your email address",
            "autocomplete": "email",
        })
    )

    class Meta:
        model = CustomerProfile
        fields = ["phone"]

        widgets = {
            "phone": forms.TextInput(attrs={
                "placeholder": "Enter 10-digit mobile number",
                "type": "tel",
                "inputmode": "tel",
                "maxlength": "15",
            })
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)

        self.user = user

        if user:
            self.fields["first_name"].initial = user.first_name
            self.fields["last_name"].initial = user.last_name
            self.fields["email"].initial = user.email

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()

        if User.objects.filter(email__iexact=email).exclude(
            pk=self.user.pk
        ).exists():
            raise forms.ValidationError(
                "This email address is already registered."
            )

        return email

    def clean_phone(self):
        phone = re.sub(
            r"[\s-]",
            "",
            self.cleaned_data.get("phone", "")
        )

        phone = re.sub(
            r"^(?:\+91|91)(?=\d{10}$)",
            "",
            phone
        )

        if not re.fullmatch(r"[6-9]\d{9}", phone):
            raise forms.ValidationError(
                "Enter a valid 10-digit Indian mobile number."
            )

        return phone

    def save(self, commit=True):
        profile = super().save(commit=False)

        self.user.first_name = self.cleaned_data["first_name"]
        self.user.last_name = self.cleaned_data["last_name"]
        self.user.email = self.cleaned_data["email"]

        if commit:
            self.user.save()
            profile.save()

        return profile


# --------------------------------------------------
# PRODUCT REVIEW FORM
# --------------------------------------------------

from .models import ProductReview


class ProductReviewForm(forms.ModelForm):

    class Meta:
        model = ProductReview
        fields = ["rating", "comment", "photo"]

        widgets = {
            "rating": forms.Select(
                attrs={
                    "class": "review-input"
                }
            ),
            "comment": forms.Textarea(
                attrs={
                    "class": "review-input",
                    "rows": 4,
                    "placeholder": "Share your experience with this product (optional)"
                }
            ),
            "photo": forms.ClearableFileInput(
                attrs={
                    "class": "review-input",
                    "accept": "image/*"
                }
            ),
        }

        labels = {
            "rating": "Your Rating",
            "comment": "Your Review (Optional)",
            "photo": "Upload Photo (Optional)",
        }
