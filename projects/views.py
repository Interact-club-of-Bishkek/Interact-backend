import json

from django.conf import settings
from django.urls import reverse
from django.utils import timezone
from django.utils.html import strip_tags
from django.utils.safestring import mark_safe
from django.shortcuts import render
from rest_framework.response import Response
from rest_framework.generics import ListAPIView, CreateAPIView
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.permissions import AllowAny

from interact.permissions import IsManagementOrBot
from rest_framework.views import APIView
from rest_framework import generics
from photos.models import ProjectPhoto
from .models import FAQ, HeroSlide, Partner, Project, TeamMember, YearResult
from .serializers import FAQSerializer, HeroSlideSerializer, PartnerSerializer, ProjectSerializer, TeamMemberSerializer, YearResultSerializer

HERO_PHOTOS = 10  # сколько фото из альбомов показываем на главной

# --- Вспомогательная функция для архивации ---
def archive_expired_projects():
    now = timezone.now()
    Project.objects.filter(time_end__lt=now, is_archived=False, is_published=True).update(is_archived=True)

# 1. API для вывода 7 ближайших проектов (Главная страница)
class RecentProjectListView(ListAPIView):
    serializer_class = ProjectSerializer
    permission_classes = [AllowAny]

    def get_queryset(self):
        archive_expired_projects()
        queryset = Project.objects.select_related("direction").filter(
            is_archived=False, is_published=True
        ).order_by("time_start")[:7]
        return queryset


# --- HTML VIEWS ДЛЯ ПРОЕКТОВ (SSR) ---

def project_event_json(project):
    """Разметка schema.org Event: дата, место и цена проекта для поисковиков."""
    # Запись открыта с публикации проекта. Старые проекты могли занести в базу уже после начала.
    on_sale = min(project.published_at or project.created_at, project.time_start)
    finished = project.time_end < timezone.now()
    data = {
        "@context": "https://schema.org",
        "@type": "Event",
        "name": project.name,
        "description": strip_tags(project.title),
        "url": f"{settings.SITE_URL}/projects/{project.slug}/",
        "startDate": timezone.localtime(project.time_start).isoformat(),
        "endDate": timezone.localtime(project.time_end).isoformat(),
        "eventStatus": "https://schema.org/EventScheduled",
        "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
        "location": {
            "@type": "Place",
            "name": project.address,
            "address": {
                "@type": "PostalAddress",
                "streetAddress": project.address,
                "addressLocality": "Бишкек",
                "addressCountry": "KG",
            },
        },
        "organizer": {"@type": "NGO", "name": "Interact Club of Bishkek", "url": f"{settings.SITE_URL}/"},
        "performer": {"@type": "PerformingGroup", "name": "Interact Club of Bishkek"},
        "offers": {
            "@type": "Offer",
            "price": project.price,
            "priceCurrency": "KGS",
            "availability": f"https://schema.org/{'SoldOut' if finished else 'InStock'}",
            "validFrom": timezone.localtime(on_sale).isoformat(),
            "url": f"{settings.SITE_URL}/projects/{project.slug}/",
        },
    }
    if project.image:
        data["image"] = settings.SITE_URL + project.image.url
    # "<" экранируем, чтобы текст проекта не мог закрыть тег <script>
    return mark_safe(json.dumps(data, ensure_ascii=False).replace("<", "\\u003c"))


# 2. Страница деталей одного проекта
def project_details_page(request, slug):
    try:
        # Ищем проект по слагу
        project = Project.objects.get(slug=slug, is_published=True)
    except Project.DoesNotExist:
        project = None
        
    # Для несуществующего проекта нужен код 404, иначе поисковик добавит пустую страницу в индекс
    context = {'project': project, 'event_json': project_event_json(project) if project else '',
               'photos': project.photos.public() if project else []}
    return render(request, 'main_page/project-details.html', context, status=200 if project else 404)


# 3. Страница всех проектов (Каталог)
# Сама VIEW для страницы "Все проекты" (Каталог)
def projects_list_page(request):
    # 1. Проверяем даты и прячем старые проекты в архив
    archive_expired_projects()

    # 2. Достаем все актуальные проекты из БД. 
    # select_related("direction") нужен, чтобы база не тормозила при запросе категорий
    projects = Project.objects.select_related("direction").filter(
        is_archived=False, is_published=True
    ).order_by("direction__name", "time_start")

    # 3. Группируем проекты по направлениям в словарь
    grouped_projects = {}
    for p in projects:
        # Если у проекта есть направление — берем его имя, если нет — кидаем в "Разное"
        dir_name = p.direction.name if p.direction else "Разное"
        
        if dir_name not in grouped_projects:
            grouped_projects[dir_name] = []
            
        grouped_projects[dir_name].append(p)

    # 4. Отдаем наш словарь в твой HTML-шаблон
    return render(request, 'main_page/projects.html', {'grouped_projects': grouped_projects})

# --- ОСТАЛЬНЫЕ API ENDPOINTS ---

# 4. Архив (API)
class ProjectArchiveListView(ListAPIView):
    serializer_class = ProjectSerializer
    permission_classes = [AllowAny]

    def get_queryset(self):
        queryset = Project.objects.select_related("direction").filter(
            is_archived=True, is_published=True
        ).order_by("-time_end")

        direction_id = self.request.query_params.get("direction_id")
        if direction_id:
            queryset = queryset.filter(direction_id=direction_id)

        return queryset

# 5. Создание (API)
class ProjectCreateAPIView(CreateAPIView):
    queryset = Project.objects.all()
    serializer_class = ProjectSerializer
    parser_classes = [MultiPartParser, FormParser]
    # Раньше создавать проекты мог кто угодно. Теперь только администрация или бот с токеном.
    permission_classes = [IsManagementOrBot]

class YearResultListView(APIView): 
    permission_classes = [AllowAny]

    def get(self, request):
        result = YearResult.objects.order_by('year').last()
        if result:
            serializer = YearResultSerializer(result)
            return Response(serializer.data)
        return Response({}, status=404)
    
class HeroSlideListView(ListAPIView):
    serializer_class = HeroSlideSerializer
    permission_classes = [AllowAny]
    pagination_class = None

    def get_queryset(self):
        return HeroSlide.objects.filter(is_active=True).order_by('order')

    def list(self, request, *args, **kwargs):
        """Сначала слайды из админки, за ними свежие одобренные фото волонтёров."""
        photos = ProjectPhoto.objects.public().select_related('project')[:HERO_PHOTOS]
        return Response(self.get_serializer(self.get_queryset(), many=True).data + [
            {
                'image': request.build_absolute_uri(photo.image.url),
                'project_name': photo.project.name,
                'project_url': reverse('project-details-html', kwargs={'slug': photo.project.slug}) + '#photos',
            } for photo in photos])
    
class TeamMemberListView(ListAPIView):
    queryset = TeamMember.objects.filter(is_active=True)
    serializer_class = TeamMemberSerializer
    permission_classes = [AllowAny]

class FAQListView(ListAPIView):
    queryset = FAQ.objects.all().order_by('order')
    serializer_class = FAQSerializer
    permission_classes = [AllowAny]
    
class PartnerListView(generics.ListAPIView):
    queryset = Partner.objects.filter(is_active=True)
    serializer_class = PartnerSerializer
    permission_classes = [AllowAny]


# --- ОСТАЛЬНЫЕ HTML VIEWS ---

def main_page(request):
    return render(request, 'main_page/main.html', {'faqs': FAQ.objects.order_by('order')})

def promotion_page(request):
    return render(request, 'promotion/promotion.html')

def custom_page_not_found(request, exception):
    return render(request, 'error/404.html', status=404)

def about_page(request):
    return render(request, 'main_page/about.html')

def donate_page(request):
    return render(request, 'main_page/donate.html')

def sponsorship_page(request):
    return render(request, 'main_page/sponsorship.html')

def privacy_page(request):
    return render(request, 'main_page/privacy.html')

def terms_page(request):
    return render(request, 'main_page/terms.html')

def volunteer_page(request):
    return render(request, 'main_page/volunteer.html', {'faqs': FAQ.objects.order_by('order')})

def game_page(request):
    return render(request, 'main_page/game.html')  