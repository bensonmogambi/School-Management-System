from django import forms

from core.permissions import visible_institutions

from .models import Guardian, Stream, Student


class AdmitStudentForm(forms.Form):
    """Everything needed to admit a student in one go: the child, their class and the parent or guardian."""
    # Student
    first_name = forms.CharField(max_length=60)
    middle_name = forms.CharField(max_length=60, required=False)
    last_name = forms.CharField(max_length=60)
    gender = forms.ChoiceField(choices=[("", "—"), ("F", "Female"), ("M", "Male")])
    date_of_birth = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    upi = forms.CharField(label="UPI / NEMIS number", max_length=30, required=False)
    stream = forms.ModelChoiceField(label="Class", queryset=Stream.objects.none())
    residence = forms.ChoiceField(choices=Student.Residence.choices, initial=Student.Residence.DAY)
    admission_no = forms.CharField(label="Admission number", max_length=20, required=False,
                                   help_text="Leave blank to number automatically.")
    admitted_on = forms.DateField(label="Date admitted", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    takes_lunch = forms.BooleanField(label="Takes school lunch (day scholars)", required=False)
    photo = forms.ImageField(required=False)
    medical_notes = forms.CharField(label="Medical notes (allergies, conditions, medication)", required=False,
                                    widget=forms.Textarea(attrs={"rows": 2}))
    # Parent or guardian
    guardian_name = forms.CharField(label="Parent / guardian name", max_length=120)
    guardian_relationship = forms.CharField(label="Relationship", max_length=30, initial="Mother")
    guardian_phone = forms.CharField(label="Phone", max_length=20)
    guardian_alt_phone = forms.CharField(label="Other phone", max_length=20, required=False)
    guardian_email = forms.EmailField(label="Email", required=False)
    guardian_id_number = forms.CharField(label="National ID", max_length=20, required=False)
    # Consent (Data Protection Act)
    data_consent = forms.BooleanField(label="Parent consents to the school processing the child's data", required=False)
    photo_consent = forms.BooleanField(label="Parent consents to use of photos", required=False)

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["stream"].queryset = (Stream.objects.filter(grade__institution__in=visible_institutions(user))
                                          .select_related("grade__institution")
                                          .order_by("grade__institution__order", "grade__order", "grade__name", "name"))
        self.fields["stream"].label_from_instance = lambda s: f"{s.grade.institution} · {s}"

    def clean_admission_no(self):
        no = self.cleaned_data["admission_no"].strip()
        if no and Student.objects.filter(admission_no__iexact=no).exists():
            raise forms.ValidationError("Another student already has this admission number.")
        return no

    def clean_upi(self):
        upi = self.cleaned_data["upi"].strip()
        if upi and Student.objects.filter(upi__iexact=upi).exists():
            raise forms.ValidationError("A student with this UPI / NEMIS number is already registered.")
        return upi

    def clean(self):
        data = super().clean()
        if data.get("takes_lunch") and data.get("residence") == Student.Residence.BOARDER:
            self.add_error("takes_lunch", "Boarders eat in the dining hall; lunch accounts are for day scholars.")
        return data

    def existing_guardian(self):
        phone = self.cleaned_data["guardian_phone"].strip()
        return Guardian.objects.filter(phone=phone).first()
