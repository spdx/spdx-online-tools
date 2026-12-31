# SPDX-FileCopyrightText: 2022-present SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""This file contains the core logic used in the SPDX Online Tools' APP and API"""

import os
import unicodedata
from contextlib import contextmanager
from json import dumps
from pathlib import Path
from time import time
from traceback import format_exc
from urllib.parse import quote, urljoin

import jpype
import jpype.imports  # noqa: F401 - required for Java package imports
from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.utils.datastructures import MultiValueDictKeyError
from ntia_conformance_checker import SbomChecker
from spdx_license_matcher.utils import get_spdx_license_text

import app.utils as utils

UNEXPECTED_ERROR_MSG = (
    "An unexpected error occurred while processing your request. "
    "Please report this at https://github.com/spdx/spdx-online-tools/issues "
    "and include the error details below:\n"
)
JAVA_ERROR_MSG = (
    "An unexpected error was returned by the Java tools while processing your request. "
    "Please report this at https://github.com/spdx/spdx-online-tools/issues "
    "and include the error details below:\n"
)

_INVALID_FILENAME_CHARS = frozenset((
    '/',
    '\\',
    '"',
    '<',
    '>',
))
# Invisible, but needed to write Persian, several Indic scripts and some emoji
_ALLOWED_FORMAT_CHARS = frozenset((
    '\u200c',  # zero width non-joiner
    '\u200d',  # zero width joiner
))
_MAX_FILENAME_BYTES = 255
_INVALID_FILENAME_MSG = (
    "Invalid output file name. "
    "Do not include path separators or special characters."
)


def user_upload_folder(user):
    """Return the folder for this user's uploaded files, relative to MEDIA_ROOT."""
    username = str(user)
    if username in ("", ".", "..") or "/" in username or "\\" in username:
        raise ValueError("This username cannot be used to store files.")
    return f"{username}/{int(time())}"


def _has_unsafe_filename_chars(value):
    return any(
        ch in _INVALID_FILENAME_CHARS
        or (unicodedata.category(ch)[0] == "C" and ch not in _ALLOWED_FORMAT_CHARS)
        for ch in value
    )


def validate_output_base_name(base_name):
    """Validate an output base filename (without extension) and return it stripped."""
    if not isinstance(base_name, str) or _has_unsafe_filename_chars(base_name):
        raise ValueError(_INVALID_FILENAME_MSG)
    base_name = base_name.strip()
    if (
        not base_name
        or not base_name.strip(".")
        or os.path.isabs(base_name)
        or len(base_name.encode("utf-8")) > _MAX_FILENAME_BYTES
    ):
        raise ValueError(_INVALID_FILENAME_MSG)
    return base_name


def _build_safe_output_path(folder_path, base_name, extension):
    """Validate an output filename and return (filename, abs_path) inside folder_path."""
    base_name = validate_output_base_name(base_name)
    if (
        not isinstance(extension, str)
        or not extension.startswith(".")
        or _has_unsafe_filename_chars(extension)
    ):
        raise ValueError("Invalid output file format.")
    filename = base_name + extension
    if len(filename.encode("utf-8")) > _MAX_FILENAME_BYTES:
        raise ValueError(_INVALID_FILENAME_MSG)
    media_root = Path(settings.MEDIA_ROOT).resolve()
    base_dir = Path(folder_path).resolve()
    out_path = (base_dir / filename).resolve()
    if (
        not base_dir.is_relative_to(media_root)
        or base_dir == media_root
        or out_path == base_dir
        or out_path.parent != base_dir
    ):
        raise ValueError(_INVALID_FILENAME_MSG)
    return filename, str(out_path)


def initialise_jpype():
    """Start JVM if not already started.

    The SPDX Online Tools must control the lifecycle of the JVM itself,
    since the CLASSPATH must be set to include the tool.jar file in a specific
    location (JAR_ABSOLUTE_PATH in settings).
    If we let libraries, like spdx_license_matcher, start the JVM, they may not
    include the correct tool.jar in the CLASSPATH.
    """
    if not jpype.isJVMStarted():
        jpype.startJVM(
            "-ea", "-Djava.awt.headless=true", classpath=settings.JAR_ABSOLUTE_PATH
        )
        from org.spdx.library import SpdxModelFactory
        SpdxModelFactory.init()


@contextmanager
def jvm_thread():
    """Attach current thread to JVM as daemon; detach on exit.

    Guards the detach with isAttached() because spdx_license_matcher (v2.8)
    calls detachThreadFromJVM() internally, which can leave the thread already
    detached by the time the finally block runs.
    """
    JThread = jpype.JClass("java.lang.Thread")
    JThread.attachAsDaemon()
    try:
        yield
    finally:
        if JThread.isAttached():
            JThread.detach()


def license_compare_helper(request):
    """
    A helper function to compare two given licenses.
    """
    from org.spdx.tools import CompareSpdxDocs, SpdxToolsHelper, Verify
    verifyclass = Verify
    compareclass = CompareSpdxDocs
    helperclass = SpdxToolsHelper
    ajaxdict = dict()
    filelist = list()
    errorlist = list()
    result = {}
    context_dict = {}

    try:
        if request.FILES["files"]:
            # create a stable folder name and separate filesystem path vs URL
            try:
                folder = user_upload_folder(request.user)
                folder_path = os.path.join(settings.MEDIA_ROOT, folder)
                folder_url = urljoin(settings.MEDIA_URL, folder + "/")
                rfilename, out_path = _build_safe_output_path(
                    folder_path, request.POST.get("rfilename", ""), ".xlsx"
                )
            except ValueError as ex:
                msg = str(ex)
                if utils.is_ajax(request):
                    ajaxdict["type"] = "error"
                    ajaxdict["files"] = ["Output file name"]
                    ajaxdict["errors"] = [msg]
                    result['status'] = 400
                    result['response'] = dumps(ajaxdict)
                    return result
                context_dict["type"] = "error"
                context_dict["error"] = msg
                result['status'] = 400
                result['context'] = context_dict
                return result
            callfunc = [out_path]
            erroroccurred = False
            warningoccurred = False
            if (len(request.FILES.getlist("files")) < 2):
                context_dict["error"] = "Please select at least 2 files"
                result['status'] = 404
                result['context'] = context_dict
                return result
            # Loop through the list of files
            fs = FileSystemStorage(location=folder_path, base_url=folder_url)
            saved_files = []
            for myfile in request.FILES.getlist("files"):
                filename = fs.save(utils.removeSpecialCharacters(myfile.name), myfile)
                local_path = fs.path(filename)
                saved_files.append(f"{folder}/{filename}")
                callfunc.append(str(local_path))
                nameoffile, fileext = os.path.splitext(filename)
                if (nameoffile.endswith(".rdf") and fileext == ".xml") or fileext == ".rdf":
                    fileext = ".rdfxml"
                elif fileext == ".spdx":
                    fileext = ".tag"
                try:
                    filetype = helperclass.strToFileType(fileext[1:])
                    try :
                        # Call the Java function to verify for valid SPDX files.
                        retval = verifyclass.verify(str(local_path), filetype)
                        if (len(retval) > 0):
                            # If warnings raised
                            warningoccurred = True
                            filelist.append(myfile.name)
                            errorlist.append(str(retval))
                        else :
                            filelist.append(myfile.name)
                            errorlist.append("No errors found")
                    except jpype.JException as ex:
                        # Error raised by verifyclass.verifyRDFFile without exiting the application
                        filelist.append(myfile.name)
                        errorlist.append(JAVA_ERROR_MSG + str(ex))
                    except Exception:
                        # Other Exceptions
                        erroroccurred = True
                        filelist.append(myfile.name)
                        errorlist.append(UNEXPECTED_ERROR_MSG + format_exc())
                except Exception:
                    # Invalid file extension
                    erroroccurred = True
                    filelist.append(myfile.name)
                    errorlist.append("Invalid file extension for "+filename+".  Must be .xls, .xlsx, .xml, .json, .yaml, .spdx, .rdfxml")
                    errorlist.append(UNEXPECTED_ERROR_MSG + format_exc())
            result['uploaded_files'] = saved_files
            if erroroccurred is False:
                # If no errors in any of the file,call the java function with parameters as list
                try :
                    compareclass.onlineFunction(callfunc)
                except Exception:
                    # Error raised by onlineFunction
                    if utils.is_ajax(request):
                        ajaxdict["type"] = "warning2"
                        ajaxdict["files"] = filelist
                        ajaxdict["errors"] = errorlist
                        ajaxdict["toolerror"] = UNEXPECTED_ERROR_MSG + format_exc()
                        response = dumps(ajaxdict)
                        result['status'] = 400
                        result['response'] = response
                        return result
                    context_dict["type"] = "warning2"
                    context_dict["error"]= errorlist
                    result['status'] = 400
                    result['context'] = context_dict
                    return result
                medialink = folder_url + quote(rfilename, safe="")
                if warningoccurred is False:
                    # If no warning raised """
                    if utils.is_ajax(request):
                        ajaxdict["medialink"] = medialink
                        response = dumps(ajaxdict)
                        result['response'] = response
                        return result
                    context_dict["Content-Type"] = "application/vnd.ms-excel"
                    context_dict['Content-Disposition'] = 'attachment; filename="{}"'.format(rfilename)
                    context_dict["medialink"] = medialink
                    result['status'] = 200
                    result['context'] = context_dict
                    return result
                else :
                    if utils.is_ajax(request):
                        ajaxdict["type"] = "warning"
                        ajaxdict["files"] = filelist
                        ajaxdict["errors"] = errorlist
                        ajaxdict["medialink"] = medialink
                        response = dumps(ajaxdict)
                        result['status'] = 406
                        result['response'] = response
                        return result
                    context_dict["Content-Type"] = "application/vnd.ms-excel"
                    context_dict['Content-Disposition'] = 'attachment; filename="{}"'.format(rfilename)
                    context_dict["type"] = "warning"
                    context_dict["medialink"] = medialink
                    result['status'] = 406
                    result['context'] = context_dict
                    return result
            else :
                if utils.is_ajax(request):
                    ajaxdict["files"] = filelist
                    ajaxdict["type"] = "error"
                    ajaxdict["errors"] = errorlist
                    response = dumps(ajaxdict)
                    result['status'] = 400
                    result['response'] = response
                    return result
                context_dict["type"] = "error"
                context_dict["error"] = errorlist
                result['status'] = 400
                result['context'] = context_dict
                return result
        else :
            context_dict["error"] = "File Not Uploaded"
            context_dict["type"] = "error"
            result['status'] = 404
            result['context'] = context_dict
            return result

    except MultiValueDictKeyError:
        # If no files uploaded
        if utils.is_ajax(request):
            filelist.append("Files not selected.")
            errorlist.append("Please select at least 2 files.")
            ajaxdict["files"] = filelist
            ajaxdict["type"] = "error"
            ajaxdict["errors"] = errorlist
            response = dumps(ajaxdict)
            result['status'] = 404
            result['response'] = response
            return result
        context_dict["error"] = "Select at least two files"
        context_dict["type"] = "error"
        result['status'] = 404
        result['context'] = context_dict
        return result


def ntia_check_helper(request):
    """
    A helper function to check the NTIA minimum elements in a given file.
    """
    ajaxdict = dict()
    context_dict = {}
    result = {}
    try:
        if request.FILES["file"]:
            # Saving file to the media directory
            myfile = request.FILES["file"]
            folder = user_upload_folder(request.user)
            folder_path = os.path.join(settings.MEDIA_ROOT, folder)
            folder_url = urljoin(settings.MEDIA_URL, folder + "/")
            fs = FileSystemStorage(location=folder_path, base_url=folder_url)
            filename = fs.save(utils.removeSpecialCharacters(myfile.name), myfile)
            local_path = fs.path(filename)
            # Get other request parameters
            sbom_spec = "spdx2"
            format_ = request.POST.get("format", "").strip()
            if format_.startswith("SPDX3"):
                sbom_spec = "spdx3"
            compliance = request.POST.get("compliance", "ntia")  # Default: "ntia"

            # Call the Python SBOM Checker
            schecker = SbomChecker(
                f"{str(local_path)}",
                compliance=compliance,
                sbom_spec=sbom_spec,
            )
            result_json = schecker.output_json()

            if schecker.parsing_errors or not schecker.compliant:
                if utils.is_ajax(request):
                    ajaxdict["type"] = (
                        "error" if schecker.parsing_errors else "warning"
                    )
                    ajaxdict["data"] = result_json
                    response = dumps(ajaxdict)
                    result["response"] = response
                    result["status"] = 400
                    return result

                context_dict["error"] = (
                    "This SPDX document could not be parsed."
                    if schecker.parsing_errors
                    else "This SPDX document does not meet conformance standards."
                )
                result["context"] = context_dict
                result["status"] = 400
                return result

            # Conformant: True
            if utils.is_ajax(request):
                ajaxdict["type"] = "success"
                ajaxdict["data"] = result_json
                response = dumps(ajaxdict)
                result["response"] = response
                result["status"] = 200
                return result

            result["message"] = "This SPDX document is valid."
            result["status"] = 200
            return result
        else:
            # If no file uploaded.
            if utils.is_ajax(request):
                ajaxdict = dict()
                ajaxdict["type"] = "error"
                ajaxdict["data"] = "No file uploaded"
                response = dumps(ajaxdict)
                result['response'] = response
                result['status'] = 404
                return result
            context_dict["error"] = "No file uploaded"
            result['context'] = context_dict
            result['status'] = 404
            return result
    except MultiValueDictKeyError:
        # If no files selected
        if utils.is_ajax(request):
            ajaxdict = dict()
            ajaxdict["type"] = "error"
            ajaxdict["data"] = "No files selected."
            response = dumps(ajaxdict)
            result['response'] = response
            result['status'] = 404
            return result
        context_dict["error"] = "No files selected."
        result['context'] = context_dict
        result['status'] = 404
        return result
    except Exception:
        # Other error raised
        if utils.is_ajax(request):
            ajaxdict = dict()
            ajaxdict["type"] = "error"
            ajaxdict["data"] = (
                "<p class='error-log-lead'>" + UNEXPECTED_ERROR_MSG + "</p>"
                + "<pre class='error-log'>" + format_exc() + "</pre>"
            )
            response = dumps(ajaxdict)
            result['response'] = response
            result['status'] = 400
            return result
        context_dict["error"] = UNEXPECTED_ERROR_MSG + format_exc()
        result['context'] = context_dict
        result['status'] = 400
        return result


def license_validate_helper(request):
    """
    A helper function to validate the given license file in various formats.
    """
    from org.spdx.tools import Verify as verifyclass
    ajaxdict = dict()
    context_dict = {}
    result = {}
    try :
        if request.FILES["file"]:
            # Saving file to the media directory
            myfile = request.FILES['file']
            folder = user_upload_folder(request.user)
            folder_path = os.path.join(settings.MEDIA_ROOT, folder)
            folder_url = urljoin(settings.MEDIA_URL, folder + '/')
            fs = FileSystemStorage(location=folder_path, base_url=folder_url)
            filename = fs.save(utils.removeSpecialCharacters(myfile.name), myfile)
            local_path = fs.path(filename)
            result['uploaded_file'] = f"{folder}/{filename}"
            formatstr = request.POST["format"]
            serFileTypeEnum = jpype.JClass("org.spdx.tools.SpdxToolsHelper$SerFileType")
            fileformat = serFileTypeEnum.valueOf(formatstr)

            # Call the Java function with parameters
            retval = verifyclass.verify(str(local_path), fileformat)

            if (len(retval) > 0):
                # If any warnings are returned
                if utils.is_ajax(request):
                    ajaxdict["type"] = "warning"
                    warnings = str(retval)
                    ajaxdict["data"] = "The following warning(s) were raised:<br />\n" + warnings.replace('\n', '<br />\n')
                    response = dumps(ajaxdict)
                    result['response'] = response
                    result['status'] = 400
                    return result
                context_dict["error"] = retval
                result['context'] = context_dict
                result['status'] = 400
                return result
            if utils.is_ajax(request):
                # Valid SPDX document
                ajaxdict["data"] = "This SPDX document is valid."
                response = dumps(ajaxdict)
                result['response'] = response
                result['status'] = 200
                return result
            message = "This SPDX document is valid."
            result['message'] = message
            result['status'] = 200
            return result
        else :
            # If no file uploaded
            if utils.is_ajax(request):
                ajaxdict = dict()
                ajaxdict["type"] = "error"
                ajaxdict["data"] = "No file uploaded"
                response = dumps(ajaxdict)
                result['response'] = response
                result['status'] = 404
                return result
            context_dict["error"] = "No file uploaded"
            result['context'] = context_dict
            result['status'] = 404
            return result
    except jpype.JException as ex :
        # Error raised by verifyclass.verify without exiting the application
        if utils.is_ajax(request):
            ajaxdict = dict()
            ajaxdict["type"] = "error"
            ajaxdict["data"] = JAVA_ERROR_MSG + str(ex)
            response = dumps(ajaxdict)
            result['response'] = response
            result['status'] = 400
            return result
        context_dict["error"] = JAVA_ERROR_MSG + str(ex)
        result['context'] = context_dict
        result['status'] = 400
        return result
    except MultiValueDictKeyError:
        # If no files selected
        if utils.is_ajax(request):
            ajaxdict = dict()
            ajaxdict["type"] = "error"
            ajaxdict["data"] = "No files selected."
            response = dumps(ajaxdict)
            result['response'] = response
            result['status'] = 404
            return result
        context_dict["error"] = "No files selected."
        result['context'] = context_dict
        result['status'] = 404
        return result
    except Exception:
        # Other error raised
        if utils.is_ajax(request):
            ajaxdict = dict()
            ajaxdict["type"] = "error"
            ajaxdict["data"] = UNEXPECTED_ERROR_MSG + format_exc()
            response = dumps(ajaxdict)
            result['response'] = response
            result['status'] = 400
            return result
        context_dict["error"] = UNEXPECTED_ERROR_MSG + format_exc()
        result['context'] = context_dict
        result['status'] = 400
        return result


def license_check_helper(request):
    """
    A helper function to check if the given license text is present in the SPDX License List.
    """
    result = {}
    context_dict = {}
    licensetext = request.POST.get('licensetext')
    licensetext = licensetext if licensetext else request.data.get('licensetext')
    try:
        matchingId, matchingType, _ = utils.check_spdx_license(licensetext)
        if not matchingId:
            if utils.is_ajax(request):
                ajaxdict = dict()
                ajaxdict["data"] = "There are no matching SPDX listed licenses"
                response = dumps(ajaxdict)
                result['response'] = response
                result['status'] = 400
                return result
            context_dict["error"] = "There are no matching SPDX listed licenses"
            result['context'] = context_dict
            result['status'] = 404
            return result
        else:
            matching_str = matchingType + " found.<br />The following license ID(s) match: "
            if isinstance(matchingId, list):
                matchingId = ",".join(matchingId)
            matching_str += matchingId
            if utils.is_ajax(request):
                ajaxdict = dict()
                ajaxdict["data"] = matching_str
                response = dumps(ajaxdict)
                result['response'] = response
                result['status'] = 200
                return result
            context_dict["output"] = str(matching_str)
            result['context'] = context_dict
            result['status'] = 200
            return result
    except jpype.JException as ex :
        # Java exception raised without exiting the application
        if utils.is_ajax(request):
            ajaxdict = dict()
            ajaxdict["data"] = JAVA_ERROR_MSG + str(ex)
            response = dumps(ajaxdict)
            result['response'] = response
            result['status'] = 404
            return result
        context_dict["error"] = JAVA_ERROR_MSG + str(ex)
        result['context'] = context_dict
        result['status'] = 404
        return result
    except Exception:
        # Other exception raised
        if utils.is_ajax(request):
            ajaxdict = dict()
            ajaxdict["data"] = UNEXPECTED_ERROR_MSG + format_exc()
            response = dumps(ajaxdict)
            result['response'] = response
            result['status'] = 404
            return result
        context_dict["error"] = UNEXPECTED_ERROR_MSG + format_exc()
        result['context'] = context_dict
        result['status'] = 404
        return result


def license_convert_helper(request):
    """
    A helper function to help in conversion of the license from one format to another.
    """
    from org.spdx.tools import SpdxConverter as spdxConverter, Verify as verifyclass
    serFileTypeEnum = jpype.JClass("org.spdx.tools.SpdxToolsHelper$SerFileType")
    ajaxdict = dict()
    result = {}
    context_dict = {}

    try:
        if request.FILES["file"]:
            # Saving file to media directory
            option1 = request.POST.get("from_format", "")
            option2 = request.POST.get("to_format", "")
            content_type = utils.formatToContentType(option2)
            allowed_exts = utils.ALLOWED_OUTPUT_EXTENSIONS.get(option2)
            raw_cfileformat = request.POST.get("cfileformat", "")
            cfileformat = (
                raw_cfileformat if raw_cfileformat != "" else utils.getFileFormat(option2)
            )
            try:
                folder = user_upload_folder(request.user)
                folder_path = os.path.join(settings.MEDIA_ROOT, folder)
                folder_url = urljoin(settings.MEDIA_URL, folder + '/')
                if not allowed_exts or cfileformat not in allowed_exts:
                    raise ValueError("Invalid output file format.")
                convertfile, out_path = _build_safe_output_path(
                    folder_path, request.POST.get("cfilename", ""), cfileformat
                )
            except ValueError as ex:
                msg = str(ex)
                if utils.is_ajax(request):
                    ajaxdict["type"] = "error"
                    ajaxdict["data"] = msg
                    result['status'] = 400
                    result['response'] = dumps(ajaxdict)
                    return result
                context_dict["type"] = "error"
                context_dict["error"] = msg
                result['status'] = 400
                result['context'] = context_dict
                return result
            fromFileFormat = serFileTypeEnum.valueOf(option1)
            toFileFormat = serFileTypeEnum.valueOf(option2)
            myfile = request.FILES['file']
            fs = FileSystemStorage(location=folder_path, base_url=folder_url)
            filename = fs.save(utils.removeSpecialCharacters(myfile.name), myfile)
            local_path = fs.path(filename)
            result['uploaded_file'] = f"{folder}/{filename}"

            # Call the Java function with parameters as list
            spdxConverter.convert(str(local_path), str(out_path), fromFileFormat, toFileFormat)
            warnings = verifyclass.verify(str(out_path), toFileFormat)
            medialink = folder_url + quote(convertfile, safe="")
            if (len(warnings) == 0) :
                # If no warnings raised
                if utils.is_ajax(request):
                    ajaxdict["medialink"] = medialink
                    response = dumps(ajaxdict)
                    result['response'] = response
                    return result
                context_dict['Content-Disposition'] = 'attachment; filename="{}"'.format(convertfile)
                context_dict["medialink"] = medialink
                context_dict["Content-Type"] = content_type
                result['context'] = context_dict
                result['status'] = 200
                return result
            else :
                if utils.is_ajax(request):
                    ajaxdict["type"] = "warning"
                    warnings = str(warnings)
                    ajaxdict["data"] = "The following warning(s) were raised by "+ myfile.name + ":<br />\n" + warnings.replace('\n', '<br />\n')
                    ajaxdict["medialink"] = medialink
                    response = dumps(ajaxdict)
                    result['response'] = response
                    result['status'] = 406
                    return result
                context_dict["error"] = str(warnings)
                context_dict["type"] = "warning"
                context_dict['Content-Disposition'] = 'attachment; filename="{}"'.format(convertfile)
                context_dict["Content-Type"] = content_type
                context_dict["medialink"] = medialink
                result['context'] = context_dict
                result['status'] = 406
                return result
        else :
            context_dict["error"] = "No file uploaded"
            context_dict["type"] = "error"
            result['context'] = context_dict
            result['status'] = 404
            return result
    except jpype.JException as ex :
        # Java exception raised without exiting the application
        if utils.is_ajax(request):
            ajaxdict["type"] = "error"
            ajaxdict["data"] = JAVA_ERROR_MSG + str(ex)
            response = dumps(ajaxdict)
            result['response'] = response
            result['status'] = 400
            return result
        context_dict["type"] = "error"
        context_dict["error"] = JAVA_ERROR_MSG + str(ex)
        result['context'] = context_dict
        result['status'] = 400
        return result
    except MultiValueDictKeyError:
        # If no files uploaded
        if utils.is_ajax(request):
            ajaxdict["type"] = "error"
            ajaxdict["data"] = "No files selected."
            response = dumps(ajaxdict)
            result['response'] = response
            result['status'] = 404
            return result
        context_dict["type"] = "error"
        context_dict["error"] = "No files selected."
        result['context'] = context_dict
        result['status'] = 404
        return result
    except Exception:
        # Other error raised
        if utils.is_ajax(request):
            ajaxdict["type"] = "error"
            ajaxdict["data"] = UNEXPECTED_ERROR_MSG + format_exc()
            response = dumps(ajaxdict)
            result['response'] = response
            return result
        context_dict["type"] = "error"
        context_dict["error"] = UNEXPECTED_ERROR_MSG + format_exc()
        result['context'] = context_dict
        result['status'] = 400
        return result


def license_diff_helper(request):
    """
    A helper function to check if the given license text is present in the SPDX License List.
    """
    data = {}
    licensetext = request.POST.get('licensetext')
    licensetext = licensetext if licensetext else request.data.get('licensetext')
    try:
        matchingIds, matchingType, _ = utils.check_spdx_license(licensetext)
        matches = ['Perfect match', 'Standard License match', 'Close match']
        if matchingType in matches:
            data['matchType'] = matchingType
            if isinstance(matchingIds, list):
                matchingIds = ", ".join(matchingIds)
            data['inputLicenseText'] = licensetext
            originalLicenseText = get_spdx_license_text(matchingIds)
            data['originalLicenseText'] = originalLicenseText
            data['matchIds'] = matchingIds
            statusCode = 200
            data['statusCode'] = str(statusCode)
            return data
        if not matchingIds:
            data["data"] = "There are no matching SPDX listed licenses"
            response = dumps(data)
            data['response'] = response
            data['status'] = 201
            return data
    except jpype.JException as ex :
        # Java exception raised without exiting the application
        if utils.is_ajax(request):
            ajaxdict = dict()
            ajaxdict["data"] = JAVA_ERROR_MSG + str(ex)
            response = dumps(ajaxdict)
            data['response'] = response
            data['status'] = 404
            return data
        data["error"] = JAVA_ERROR_MSG + str(ex)
        data['context'] = data
        data['status'] = 404
        return data
    except Exception:
        # Other exception raised
        if utils.is_ajax(request):
            ajaxdict = dict()
            ajaxdict["data"] = UNEXPECTED_ERROR_MSG + format_exc()
            response = dumps(ajaxdict)
            data['response'] = response
            data['status'] = 404
            return data
        data["error"] = UNEXPECTED_ERROR_MSG + format_exc()
        data['context'] = data
        data['status'] = 404
        return data
