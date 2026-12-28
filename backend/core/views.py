from django.shortcuts import render
from django.http import JsonResponse
from django.utils import timezone


def health_check(request):
    return JsonResponse({
        "application": "Agri360",
        "status": "running",
        "message": "Agri360 backend is working!",
        "timestamp": timezone.now().isoformat(),
    })
# Create your views here.
