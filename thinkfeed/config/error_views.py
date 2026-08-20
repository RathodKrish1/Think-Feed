from django.shortcuts import render

def error_400(request, exception=None):
    return render(request, 'errors/error.html', {'error_code': '400', 'message': 'Bad Request'}, status=400)

def error_403(request, exception=None):
    return render(request, 'errors/error.html', {'error_code': '403', 'message': 'Forbidden'}, status=403)

def error_404(request, exception=None):
    return render(request, 'errors/error.html', {'error_code': '404', 'message': 'Page not found'}, status=404)

def error_500(request):
    return render(request, 'errors/error.html', {'error_code': '500', 'message': 'Internal Server Error'}, status=500)
