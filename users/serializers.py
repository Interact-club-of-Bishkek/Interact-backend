from rest_framework import serializers
from django.contrib.auth import authenticate
from .models import Attendance, Volunteer, ActivityTask, ActivitySubmission, Recruitment, RecruitmentQuestion, RecruitmentApplication, RecruitmentAttachment
from directions.models import VolunteerDirection
from commands.models import Command
from commands.serializers import QuestionSerializer

def clean_unique_email(value, instance=None):
    """Почта нужна для сброса пароля: приводим к нижнему регистру и не даём занять чужую."""
    value = (value or "").strip().lower()
    if not value:
        raise serializers.ValidationError("Укажите email: он нужен для восстановления пароля.")
    taken = Volunteer.objects.filter(email__iexact=value)
    if instance is not None:
        taken = taken.exclude(pk=instance.pk)
    if taken.exists():
        raise serializers.ValidationError("Этот email уже привязан к другому аккаунту.")
    return value


# --- Регистрация ---
class VolunteerRegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True)

    class Meta:
        model = Volunteer
        # 🔥 СЮДА НУЖНО ДОБАВИТЬ 'name' и 'phone_number', иначе они отсекаются при регистрации
        fields = ['login', 'password', 'name', 'phone_number', 'email']
        extra_kwargs = {
            'name': {'required': False},
            'phone_number': {'required': False},
            'email': {'required': True, 'allow_blank': False, 'allow_null': False},
        }

    def validate_email(self, value):
        return clean_unique_email(value)

    def create(self, validated_data):
        return Volunteer.objects.create_user(**validated_data)

# --- Справочники ---
class VolunteerDirectionSerializer(serializers.ModelSerializer):
    class Meta:
        model = VolunteerDirection
        fields = ['id', 'name']

class CommandSerializer(serializers.ModelSerializer):
    questions = QuestionSerializer(many=True, read_only=True)
    
    class Meta:
        model = Command
        fields = ['id', 'title', 'slug', 'leader', 'direction', 'questions']
        # Добавляем уникальное имя для Swagger, чтобы избежать конфликта
        ref_name = 'UsersCommandSerializer'

class VolunteerSerializer(serializers.ModelSerializer):
    image_url = serializers.SerializerMethodField(read_only=True)

    direction = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=VolunteerDirection.objects.all(),
        required=False
    )

    commands = CommandSerializer(
        source='volunteer_commands',
        many=True,
        read_only=True
    )

    role_display = serializers.CharField(
        source='get_role_display',
        read_only=True
    )

    is_team_leader = serializers.SerializerMethodField()
    yellow_card_count = serializers.SerializerMethodField()

    class Meta:
        model = Volunteer

        fields = [
            'id',
            'login',
            'name',
            'phone_number',
            'email',
            'image',
            'image_url',
            'role',
            'role_display',
            'direction',
            'commands',
            'point',
            'yellow_card_count',
            'is_team_leader',
            'point_goal'
        ]

        read_only_fields = [
            'point',
            'role',
            'login',
            'yellow_card_count',
        ]

    def validate_email(self, value):
        value = (value or "").strip().lower()
        instance = self.instance
        if not value:
            # Пустую почту принимаем только у тех, у кого её и не было, чтобы не ломать
            # сохранение старых профилей; удалить существующую почту нельзя.
            if instance is not None and instance.email:
                raise serializers.ValidationError("Email нельзя удалить: он нужен для восстановления пароля.")
            return instance.email if instance is not None else None
        if instance is not None and (instance.email or "").lower() == value:
            return value
        return clean_unique_email(value, instance)

    def get_image_url(self, obj):
        if obj.image:
            request = self.context.get('request')
            return (
                request.build_absolute_uri(obj.image.url)
                if request
                else obj.image.url
            )
        return None

    def get_is_team_leader(self, obj):
        return Command.objects.filter(leader=obj).exists()

    def get_yellow_card_count(self, obj):
        return obj.yellow_cards.count()
    
# --- Задачи (для баллов) ---
class ActivityTaskSerializer(serializers.ModelSerializer):
    command_name = serializers.CharField(source='command.title', read_only=True, default=None)
    command_id = serializers.IntegerField(source='command.id', read_only=True, default=None)
    title_en = serializers.CharField(read_only=True)
    direction_id = serializers.SerializerMethodField()

    class Meta:
        model = ActivityTask
        fields = [
            'id', 'title', 'title_en', 'points', 
            'is_flexible', 'command_id', 'command_name', 'direction_id'
        ]

    def get_direction_id(self, obj):
        if obj.command and obj.command.direction:
            return obj.command.direction.id
        return None

class ActivitySubmissionSerializer(serializers.ModelSerializer):
    task_details = ActivityTaskSerializer(source='task', read_only=True)
    volunteer_name = serializers.ReadOnlyField(source='volunteer.name')
    volunteer_id = serializers.IntegerField(read_only=True)
    
    # 🔥 ЯВНО указываем, что эти поля принимают ID (для записи)
    command = serializers.PrimaryKeyRelatedField(
        queryset=Command.objects.all(), 
        required=False, 
        allow_null=True
    )
    direction = serializers.PrimaryKeyRelatedField(
        queryset=VolunteerDirection.objects.all(), 
        required=False, 
        allow_null=True
    )

    quantity = serializers.IntegerField(required=False, default=1)

    command_title = serializers.ReadOnlyField(source='command.title')
    direction_name = serializers.ReadOnlyField(source='direction.name')

    class Meta:
        model = ActivitySubmission
        fields = [
            'id', 'task', 'date', 'task_details',
            'volunteer_id', 'volunteer_name',
            'status', 'created_at', 'description', 'points_awarded',
            'command', 'direction', 'command_title', 'direction_name',
            'quantity'
        ]

class RecruitmentQuestionSerializer(serializers.ModelSerializer):
    options = serializers.SerializerMethodField()

    class Meta:
        model = RecruitmentQuestion
        fields = ['id', 'label', 'field_type', 'required', 'options']

    def get_options(self, obj):
        # 👈 Если в админке галочка "Брать варианты из направлений" включена:
        if obj.use_directions_list and obj.field_type in ['select', 'multiple_select']:
            # Достаем названия всех направлений из базы данных
            return list(VolunteerDirection.objects.values_list('name', flat=True))
        
        # Иначе возвращаем обычный JSON-список, который вы заполнили вручную
        return obj.options if isinstance(obj.options, list) else []

class RecruitmentSerializer(serializers.ModelSerializer):
    questions = RecruitmentQuestionSerializer(many=True, read_only=True)
    
    class Meta:
        model = Recruitment
        fields = ['id', 'title', 'slug', 'description', 'start_date', 'end_date', 'questions']

class RecruitmentAttachmentSerializer(serializers.ModelSerializer):
    file = serializers.SerializerMethodField()

    class Meta:
        model = RecruitmentAttachment
        fields = ['id', 'file', 'label']

    def get_file(self, obj):
        if not obj.file:
            return None
        # Убираем request.build_absolute_uri, чтобы Docker не ломал домен.
        # Просто отдаем относительный путь, а JS на фронтенде сам подставит нужный домен.
        return obj.file.url

class RecruitmentApplicationSerializer(serializers.ModelSerializer):
    # ✅ Убрали source='recruitmentattachment_set', так как related_name и так равен 'files'
    files = RecruitmentAttachmentSerializer(many=True, read_only=True) 
    
    recruitment_title = serializers.CharField(source='recruitment.title', read_only=True)
    recruitment_slug = serializers.CharField(source='recruitment.slug', read_only=True)
    applicant_name = serializers.SerializerMethodField()
    formatted_answers = serializers.SerializerMethodField()

    class Meta:
        model = RecruitmentApplication
        fields = [
            'id', 'status', 'created_at', 'answers', 
            'recruitment_title', 'recruitment_slug', 
            'applicant_name', 'formatted_answers', 'files'
        ]

    def get_applicant_name(self, obj):
        if obj.answers:
            for k, v in obj.answers.items():
                if any(word in k.lower() for word in ['имя', 'фио', 'name', 'фамилия']):
                    if isinstance(v, str) and v.strip():
                        return v
            vals = list(obj.answers.values())
            if vals and isinstance(vals[0], str):
                return vals[0]
        if obj.volunteer and obj.volunteer.get_full_name():
            return obj.volunteer.get_full_name()
        return "Волонтер #" + str(obj.id)
        
    def get_formatted_answers(self, obj):
        if not obj.answers or not isinstance(obj.answers, dict):
            return {}
        
        q_ids = [int(k[2:]) for k in obj.answers.keys() if k.startswith('q_') and k[2:].isdigit()]
        questions = RecruitmentQuestion.objects.filter(id__in=q_ids)
        q_map = {f"q_{q.id}": q.label for q in questions}
        
        readable_answers = {}
        for key, value in obj.answers.items():
            question_text = q_map.get(key, key)
            readable_answers[question_text] = value
            
        return readable_answers

# --- 🔥 ИСПРАВЛЕННЫЙ СПИСОК ДЛЯ КУРАТОРА ---
class VolunteerListSerializer(serializers.ModelSerializer):
    direction = VolunteerDirectionSerializer(many=True, read_only=True)
    
    # Используем DecimalField вместо IntegerField, чтобы видеть баллы типа 0.5
    local_points = serializers.DecimalField(max_digits=10, decimal_places=1, read_only=True)
    
    # === ГЛАВНОЕ ИСПРАВЛЕНИЕ ===
    # Добавляем рассчитанное нами честное "Всего"
    calculated_total = serializers.DecimalField(max_digits=10, decimal_places=1, read_only=True)
    
    yellow_card_count = serializers.IntegerField(read_only=True)
    volunteer_commands = serializers.SerializerMethodField()

    class Meta:
        model = Volunteer
        fields = [
            'id', 'name', 'login', 'direction', 
            'calculated_total', # Заменили 'point' на это поле
            'local_points', 
            'yellow_card_count', 
            'volunteer_commands'
        ]

    def get_volunteer_commands(self, obj):
        # Оптимально возвращаем список команд
        return obj.volunteer_commands.values('id', 'title')



# --- Вспомогательные ---
class VolunteerLoginSerializer(serializers.Serializer):
    login = serializers.CharField()
    password = serializers.CharField(write_only=True)

    def validate(self, attrs):
        user = authenticate(login=attrs['login'], password=attrs['password'])
        if not user:
            raise serializers.ValidationError("Неверные данные")
        attrs['user'] = user
        return attrs

class BotAuthSerializer(serializers.Serializer):
    access_type = serializers.ChoiceField(choices=[('volunteer', 'volunteer'), ('curator', 'curator'), ('commands', 'commands')])
    password = serializers.CharField()

class AttendanceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Attendance
        fields = ['id', 'volunteer', 'direction', 'date', 'status']

class BulkAttendanceSerializer(serializers.Serializer):
    direction_id = serializers.IntegerField()
    date = serializers.DateField()
    records = serializers.ListField(
        child=serializers.DictField()
    )


from rest_framework import serializers
from .models import MiniTeam, MiniTeamMembership, SponsorTask

class MiniTeamMembershipSerializer(serializers.ModelSerializer):
    """Сериализатор для участников мини-команды (с деталями волонтера)"""
    volunteer_name = serializers.CharField(source='volunteer.name', read_only=True)
    volunteer_login = serializers.CharField(source='volunteer.login', read_only=True)
    role_display = serializers.CharField(source='get_role_display', read_only=True)

    class Meta:
        model = MiniTeamMembership
        fields = [
            'id', 'volunteer', 'volunteer_name', 'volunteer_login', 
            'role', 'role_display', 'assigned_by'
        ]
        read_only_fields = ['assigned_by']


class MiniTeamSerializer(serializers.ModelSerializer):
    """Сериализатор для мини-команд"""
    # Вложенный сериализатор, чтобы сразу отдавать список участников
    members = MiniTeamMembershipSerializer(source='memberships', many=True, read_only=True)
    
    # Для удобства отдаем названия родительских групп
    direction_name = serializers.CharField(source='direction.name', read_only=True)
    command_title = serializers.CharField(source='command.title', read_only=True)

    class Meta:
        model = MiniTeam
        fields = [
            'id', 'title', 'direction', 'direction_name', 
            'command', 'command_title', 'members', 'created_at'
        ]


class SponsorTaskSerializer(serializers.ModelSerializer):
    """Сериализатор для задач (базы спонсоров)"""
    assigned_volunteer_name = serializers.CharField(source='assigned_volunteer.name', read_only=True)
    miniteam_title = serializers.CharField(source='miniteam.title', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)

    class Meta:
        model = SponsorTask
        fields = [
            'id', 'miniteam', 'miniteam_title', 'sponsor_name', 'contact_info',
            'assigned_volunteer', 'assigned_volunteer_name', 'status', 'status_display',
            'comment', 'created_at', 'updated_at'
        ]
