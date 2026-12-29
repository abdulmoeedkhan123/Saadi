"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
from django.conf import settings
from django.conf.urls.static import static
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.contrib import admin
from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path
from core.views import health_check
from core.operations_views import operations_dashboard
from roznamcha.views import workspace

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health/", health_check),
    path("roznamcha/", workspace, name="roznamcha-workspace"),
    path("operations/", operations_dashboard, name="operations-dashboard"),
    path("api/v1/", include("core.urls")),
    path("api/v1/workforce/", include("workforce.urls")),
    path("api/v1/roznamcha/", include("roznamcha.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
