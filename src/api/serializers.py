# SPDX-FileCopyrightText: 2017 Rohit Lodha
# Copyright (c) 2017 Rohit Lodha
# SPDX-License-Identifier: Apache-2.0

from rest_framework import serializers

from api.models import ValidateFileUpload, ConvertFileUpload, CompareFileUpload, SubmitLicenseModel
from app.core import validate_output_base_name

# Disks allow 255 bytes. Django adds up to 8 when a file with the same name exists.
UPLOAD_NAME_MAX_BYTES = 247


def validate_upload_name(file):
    """Refuse a name that cannot be saved: a character can take up to 4 bytes."""
    if len(file.name.encode('utf-8', 'surrogatepass')) > UPLOAD_NAME_MAX_BYTES:
        raise serializers.ValidationError('This file name is too long. Please use a shorter one.')


# The database column is longer, because it also stores the folder.
UPLOAD_NAME = {'max_length': 100, 'validators': [validate_upload_name]}


class ValidateSerializer(serializers.HyperlinkedModelSerializer):
    """POST validate API request fields"""
    owner = serializers.SlugRelatedField(
        read_only=True,
        slug_field='id'
    )
    class Meta:
        model = ValidateFileUpload
        fields = ('created', 'file', 'owner')
        extra_kwargs = {'file': UPLOAD_NAME}

class ValidateSerializerReturn(serializers.ModelSerializer):
    """Response Fields to be returned to the user"""
    class Meta:
        model = ValidateFileUpload
        fields = ('created', 'file', 'owner','result','status')

class ConvertSerializer(serializers.HyperlinkedModelSerializer):
    """POST convert API request fields"""
    owner = serializers.SlugRelatedField(
        read_only=True,
        slug_field='id'
    )

    def validate_cfilename(self, value):
        try:
            return validate_output_base_name(value)
        except ValueError as ex:
            raise serializers.ValidationError(str(ex))

    class Meta:
        model = ConvertFileUpload
        fields = ('created', 'file', 'owner','cfilename','from_format','to_format','tagToRdfFormat')
        extra_kwargs = {'file': UPLOAD_NAME}

class ConvertSerializerReturn(serializers.ModelSerializer):
    """Response Fields to be returned to the user"""
    class Meta:
        model = ConvertFileUpload
        fields = ('created', 'file', 'owner','result','from_format','to_format','tagToRdfFormat','cfilename','message','status')

class CompareSerializer(serializers.HyperlinkedModelSerializer):
    """POST compare API request fields"""
    owner = serializers.SlugRelatedField(
        read_only=True,
        slug_field='id'
    )

    def validate_rfilename(self, value):
        try:
            return validate_output_base_name(value)
        except ValueError as ex:
            raise serializers.ValidationError(str(ex))

    class Meta:
        model = CompareFileUpload
        fields = ('created', 'file1','file2', 'owner','rfilename')
        extra_kwargs = {'file1': UPLOAD_NAME, 'file2': UPLOAD_NAME}

class CompareSerializerReturn(serializers.ModelSerializer):
    """Response Fields to be returned to the user"""
    class Meta:
        model = CompareFileUpload
        fields = ('created', 'file1','file2', 'owner','result','rfilename','message','status')


class CheckLicenseSerializer(serializers.Serializer):
    """POST validate API request fields"""
    file = serializers.FileField()

    class Meta:
        fields = ('file', )


class SubmitLicenseSerializer(serializers.HyperlinkedModelSerializer):
    """POST license submit API request fields"""
    owner = serializers.SlugRelatedField(
        read_only=True,
        slug_field='id'
    )
    # OSI_CHOICES mixes int 0 and strings; override with all-string keys for schema compatibility.
    osiApproved = serializers.ChoiceField(
        choices=[
            ("-", "-"),
            ("Approved", "Approved"),
            ("Not Submitted", "Not Submitted"),
            ("Pending", "Submitted, but pending"),
            ("Rejected", "Rejected"),
            ("Unknown", "Don't know"),
        ],
        required=False,
        default="-",
    )

    class Meta:
        model = SubmitLicenseModel
        fields = ('created','owner','fullname','shortIdentifier','licenseAuthorName','userEmail','sourceUrl','osiApproved','comments','licenseHeader','text','result','status')

class SubmitLicenseSerializerReturn(serializers.ModelSerializer):
    """Response Fields to be returned to the user"""
    class Meta:
        model = SubmitLicenseModel
        fields = ('created','owner','result','status')
