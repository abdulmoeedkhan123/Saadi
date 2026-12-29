from django.shortcuts import render
from roznamcha.api import denied


def workspace(request):
    error = denied(request)
    if error:
        from django.http import HttpResponse
        return HttpResponse(error.content, status=error.status_code, content_type="application/json")
    return render(request, "roznamcha/workspace.html")
