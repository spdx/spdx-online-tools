# SPDX-FileCopyrightText: 2017 Rohit Lodha
# Copyright (c) 2017 Rohit Lodha
# SPDX-License-Identifier: Apache-2.0

from django.contrib.auth.models import User
from django.db import models
from time import time

OSI_CHOICES = (
    (0, "-"),
    ("Approved", "Approved"),
    ("Not Submitted", "Not Submitted"),
    ("Pending", "Submitted, but pending"),
    ("Rejected", "Rejected"),
    ("Unknown", "Don't know")
)

def user_directory_path(instance, filename):
    # file will be uploaded to MEDIA_ROOT/<username>/<filename>
    return 'apifiles/{0}/{1}/{2}'.format(instance.owner.username, int(time()), filename)

# Long enough for "<username>/<folder>/<file name>": a username has up to 150
# characters and the API accepts file names of up to 100.
FILE_PATH_MAX_LENGTH = 512

class ValidateFileUpload(models.Model):

    created = models.DateTimeField(auto_now_add=True)
    owner = models.ForeignKey(User, to_field='id', on_delete=models.CASCADE)
    file = models.FileField(upload_to=user_directory_path, max_length=FILE_PATH_MAX_LENGTH)
    result = models.CharField(max_length=128,null=False,blank=False)
    status = models.IntegerField(default=200,blank=False)

class ConvertFileUpload(models.Model):

    created = models.DateTimeField(auto_now_add=True)
    owner = models.ForeignKey(User, to_field='id', on_delete=models.CASCADE)
    from_format = models.CharField(max_length=16,null=False,blank=False)
    to_format = models.CharField(max_length=16,null=False,blank=False)
    tagToRdfFormat = models.CharField(max_length=16,null=True,blank=True)
    cfilename = models.CharField(max_length=32,null=False,blank=False)
    # A link to the output file, or an error message of any length
    result = models.TextField(null=False,blank=False)
    message = models.CharField(max_length=64,null=False,blank=False)
    file = models.FileField(upload_to=user_directory_path, max_length=FILE_PATH_MAX_LENGTH)
    status = models.IntegerField(default=200,blank=False)

class CompareFileUpload(models.Model):
    
    created = models.DateTimeField(auto_now_add=True)
    owner = models.ForeignKey(User, to_field='id', on_delete=models.CASCADE)
    # A link to the output file, or an error message of any length
    result = models.TextField(null=False,blank=False)
    message = models.CharField(max_length=64,null=False,blank=False)
    file1 = models.FileField(upload_to=user_directory_path, max_length=FILE_PATH_MAX_LENGTH)
    file2 = models.FileField(upload_to=user_directory_path, max_length=FILE_PATH_MAX_LENGTH)
    rfilename = models.CharField(max_length=32,null=False,blank=False)
    status = models.IntegerField(default=200,blank=False)


class SubmitLicenseModel(models.Model):

    created = models.DateTimeField(auto_now_add=True)
    owner = models.ForeignKey(User, to_field='id', on_delete=models.CASCADE)
    licenseAuthorName = models.CharField(max_length=100, default="", blank=True, null=True)
    fullname = models.CharField(max_length=70)
    shortIdentifier = models.CharField(max_length=25)
    userEmail = models.EmailField(max_length=35)
    #notes = models.CharField(max_length=255, default="")
    result = models.CharField(max_length=128, blank=True, null=True)
    status = models.IntegerField(default=200,  blank=False)
    sourceUrl = models.CharField(max_length=255, default="", blank=True, null=True)
    osiApproved = models.CharField(max_length=15, choices=OSI_CHOICES, default=0)
    comments = models.TextField(default="", blank=True, null=True)
    licenseHeader = models.CharField(max_length=25, default="", blank=True, null=True)
    text = models.TextField(default="")
    xml = models.TextField(default="")
