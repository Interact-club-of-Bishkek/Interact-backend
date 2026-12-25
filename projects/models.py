from django.db import models
from django.core.exceptions import ValidationError
from django.urls import reverse
from directions.models import ProjectDirection
from django.utils import timezone
from django.utils.text import slugify



# Без чего проект нельзя показать на сайте. Черновику достаточно названия.
REQUIRED_TO_PUBLISH = ("image", "title", "category", "phone_number", "address", "time_start", "time_end")

_TRANSLIT = str.maketrans({
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh", "з": "z", "и": "i", "й": "y",
    "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f",
    "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu",
    "я": "ya", "ң": "n", "ө": "o", "ү": "u",
})


class Project(models.Model):
    
    CATEGORY_CHOICES = [
        ("sport", "Спорт"),
        ("cyber_sport", "Киберспорт"),
        ("education", "Образование"),
        ("fundraising", "Фандрайзинг"),
        ("cultural", "Культура"),
    ]
    image = models.ImageField(verbose_name='Обложка', upload_to='project/', blank=True)
    name = models.CharField(verbose_name='Название проекта', max_length=100)
    title = models.TextField(verbose_name='Описание проекта', max_length=5000, blank=True)
    slug = models.SlugField(unique=True, blank=True)
    direction = models.ForeignKey(
        ProjectDirection,
        on_delete=models.CASCADE,
        verbose_name='Направление',
        related_name='projects',
        null=True,
        blank=True
    )    
    price = models.IntegerField(verbose_name='Цена', default=0)
    category = models.CharField(max_length=50, choices=CATEGORY_CHOICES, verbose_name='Категория', blank=True)

    phone_number = models.CharField(max_length=50, verbose_name="Номер для записи", blank=True)
    address = models.CharField(max_length=200, verbose_name="Адрес", blank=True)

    time_start = models.DateTimeField(verbose_name="Время начала", null=True, blank=True)
    time_end = models.DateTimeField(verbose_name="Время конца", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    is_archived = models.BooleanField(default=False, verbose_name='В архиве')
    is_published = models.BooleanField(
        default=True, verbose_name='Опубликован',
        help_text='Пока выключено, проект «не готов» и на сайте его не видно')
    published_at = models.DateTimeField(verbose_name='Когда опубликован', null=True, blank=True, editable=False)

    just_published = False  # это сохранение впервые показало проект на сайте (см. notifications)

    @classmethod
    def archive_expired(cls):
        now = timezone.now()
        cls.objects.filter(time_end__lt=now, is_archived=False, is_published=True).update(is_archived=True)

    def __str__(self):
        return self.name

    class Meta:
        verbose_name = 'Проект'
        verbose_name_plural = 'Проекты'

    def get_absolute_url(self):
        return reverse('project-detail', kwargs={'slug': self.slug})
        
    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = self._unique_slug()
        was_published = self.pk and Project.objects.filter(pk=self.pk, is_published=True).exists()
        self.just_published = self.is_published and not was_published and self.published_at is None
        if self.just_published:
            self.published_at = timezone.now()
        super().save(*args, **kwargs)

    def _unique_slug(self):
        base = slugify(self.name.lower().translate(_TRANSLIT))[:40].strip("-") or "project"
        slug, number = base, 2
        while Project.objects.filter(slug=slug).exclude(pk=self.pk).exists():
            slug, number = f"{base}-{number}", number + 1
        return slug

    def missing_fields(self):
        """Названия полей, которые нужно заполнить перед публикацией."""
        return [str(self._meta.get_field(name).verbose_name) for name in REQUIRED_TO_PUBLISH
                if not getattr(self, name)]

    def clean(self):
        if self.time_start and self.time_end and self.time_start > self.time_end:
            raise ValidationError({"time_end": "Время конца раньше времени начала."})
        if self.is_published and self.missing_fields():
            raise ValidationError("Чтобы опубликовать проект, заполните: " + ", ".join(self.missing_fields()).lower()
                                  + ". Или снимите «Опубликован».")

class Partner(models.Model):
    name = models.CharField(max_length=200, verbose_name='Название партнера')
    logo = models.ImageField(upload_to='partners/', verbose_name='Логотип партнера')
    link = models.URLField(max_length=500, blank=True, null=True, verbose_name='Ссылка на сайт партнера')
    order = models.IntegerField(default=0, verbose_name='Порядок отображения')
    is_active = models.BooleanField(default=True, verbose_name='Активен')

    class Meta:
        verbose_name = 'Партнер'
        verbose_name_plural = 'Партнеры'
        ordering = ['order', 'name']

    def __str__(self):
        return self.name


class HeroSlide(models.Model):
    """Слайд на главной. Обязательно только фото, текст и кнопка — по желанию."""

    image = models.ImageField(
        upload_to='hero_slides/',
        verbose_name="Фото",
        help_text="Лучше всего 1920×1080 (16:9): такое фото видно целиком и на компьютере, и на телефоне."
    )
    badge = models.CharField(
        max_length=100,
        verbose_name="Бейдж (надзаголовок)",
        help_text="Например: Сезон 2025-2026",
        blank=True
    )
    title = models.CharField(max_length=200, verbose_name="Заголовок", blank=True)
    description = models.TextField(verbose_name="Описание", blank=True)

    button_text = models.CharField(max_length=50, verbose_name="Текст кнопки", blank=True)
    button_url = models.CharField(
        max_length=255,
        verbose_name="Ссылка кнопки",
        help_text="Например /volunteer/ или https://... Кнопка появится, только если заполнены и текст, и ссылка.",
        blank=True
    )

    # Служебные поля
    is_active = models.BooleanField(default=True, verbose_name="Активен")
    order = models.PositiveIntegerField(default=0, verbose_name="Порядок сортировки")

    class Meta:
        verbose_name = "Слайд на главной"
        verbose_name_plural = "Слайды на главной"
        ordering = ['order']

    def __str__(self):
        return self.title or f"Фото №{self.pk}"
    

class YearResult(models.Model):
    year = models.IntegerField(verbose_name="Год", default=2026, unique=True) # <-- ДОБАВЛЕНО ПОЛЕ ГОДА
    sport = models.IntegerField(verbose_name='Спорт')
    cyber_sport = models.IntegerField(verbose_name='Киберспорт')
    education = models.IntegerField(verbose_name='Образование')
    fundraising = models.IntegerField(verbose_name='Фандрайзинг')
    cultural = models.IntegerField(verbose_name='Культура')
    total_amount = models.IntegerField(verbose_name='Общая сумма')

    class Meta:
        verbose_name = 'Результат года'
        verbose_name_plural = 'Результаты года'
        
    def __str__(self): # <-- ДОБАВЛЕНО
        return f"Статистика за {self.year} год"

# ... (HeroSlide остается без изменений, там __str__ есть) ...

class TeamMember(models.Model):
    full_name = models.CharField(max_length=255, verbose_name="ФИО")
    position = models.CharField(max_length=255, verbose_name="Должность")
    photo = models.ImageField(upload_to='team/', verbose_name="Фото")
    order = models.PositiveIntegerField(default=0, verbose_name="Порядок")
    is_active = models.BooleanField(default=True)
    description = models.TextField(verbose_name="Описание", blank=True)
    class Meta:
        verbose_name = "Член команды"
        verbose_name_plural = "Команда"
        ordering = ['order']

    def __str__(self): # <-- ДОБАВЛЕНО
        return f"{self.full_name} ({self.position})"

class FAQ(models.Model):
    question = models.CharField(max_length=500, verbose_name="Вопрос")
    answer = models.TextField(verbose_name="Ответ")
    order = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = "Вопрос-ответ"
        verbose_name_plural = "FAQ"
        ordering = ['order']

    def __str__(self): # <-- ДОБАВЛЕНО
        return self.question