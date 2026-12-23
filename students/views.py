from uuid import uuid4

from django.contrib import messages
from django.contrib.messages import get_messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render

from . import ai_helper, documents, reports, services
from .forms import AskAIForm, ExcelImportForm, StudentForm
from .models import Student


def _search_history(request):
    return request.session.get("search_history", [])


def _discard_stale_ai_alerts(request):
    storage = get_messages(request)
    for message in list(storage):
        text = str(message)
        if "OpenAI rejected" in text or "OPENAI_API_KEY" in text:
            storage.discard(message)



def dashboard(request):
    q = request.GET.get("q", "").strip()
    students = Student.objects.all()
    if q:
        students = students.filter(
            Q(full_name__icontains=q) | Q(roll_number__icontains=q)
            | Q(department__icontains=q) | Q(class_name__icontains=q))
    paginator = Paginator(students, 15)
    match_count = paginator.count
    page = paginator.get_page(request.GET.get("page"))
    return render(request, "dashboard.html",
                  {"page": page, "q": q, "total": Student.objects.count(),
                   "match_count": match_count})



def student_add(request):
    form = StudentForm(request.POST or None)
    import_form = ExcelImportForm(request.POST or None, request.FILES or None)
    import_result = None

    if request.method == "POST" and "import_persons" in request.POST:
        if import_form.is_valid():
            try:
                import_result = services.import_students_from_excel(
                    import_form.cleaned_data["file"])
            except services.ImportFileError as exc:
                messages.error(request, str(exc))
            else:
                messages.success(request, f"Import finished: {import_result.created} created, "
                                          f"{import_result.updated} updated, "
                                          f"{len(import_result.errors)} skipped.")
                return redirect("student_add")
    elif request.method == "POST" and form.is_valid():
        student = form.save()
        messages.success(request, f"Person {student.full_name} added.")
        return redirect("dashboard")

    return render(request, "student_form.html", {
        "form": form,
        "import_form": import_form,
        "import_result": import_result,
        "required": services.REQUIRED_COLUMNS,
        "optional": services.OPTIONAL_COLUMNS,
        "title": "Add Person",
    })



def student_edit(request, pk):
    student = get_object_or_404(Student, pk=pk)
    form = StudentForm(request.POST or None, instance=student)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Person updated.")
        return redirect("dashboard")
    return render(request, "student_form.html", {"form": form, "title": "Edit Person"})



def student_delete(request, pk):
    student = get_object_or_404(Student, pk=pk)
    if request.method == "POST":
        student.delete()
        messages.success(request, "Person deleted.")
        return redirect("dashboard")
    return render(request, "student_confirm_delete.html", {"student": student})



def import_excel(request):
    if request.method == "POST":
        form = ExcelImportForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                result = services.import_students_from_excel(form.cleaned_data["file"])
            except services.ImportFileError as exc:
                messages.error(request, str(exc))
            else:
                messages.success(request, f"Import finished: {result.created} created, "
                                          f"{result.updated} updated, "
                                          f"{len(result.errors)} skipped.")
    return redirect("student_add")



def ask_ai(request):
    _discard_stale_ai_alerts(request)
    form = AskAIForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        question = form.cleaned_data["question"].strip()
        uploaded = form.cleaned_data["file"]
        if uploaded:
            try:
                document_text = documents.extract_document_text(uploaded)
            except documents.DocumentReadError as exc:
                messages.error(request, str(exc))
                return render(request, "ask_ai.html", {
                    "form": form,
                    "search_history": _search_history(request),
                })
            question = (
                f"{question or 'Find the person or people described in this document.'}\n\n"
                f"Uploaded document text:\n{document_text}"
            )
        try:
            raw = ai_helper.ask_openai(question)
        except ai_helper.AIServiceError as exc:
            messages.error(request, str(exc))
        else:
            filters, warnings = ai_helper.validate_filters(raw)
            request.session["last_filters"] = filters
            request.session["last_question"] = (
                form.cleaned_data["question"]
                or (f"Search from uploaded file: {uploaded.name}" if uploaded else "")
            )
            request.session["last_warnings"] = warnings
            history = _search_history(request)
            history.insert(0, {
                "id": uuid4().hex,
                "title": request.session["last_question"][:80],
                "question": request.session["last_question"],
                "filters": filters,
                "warnings": warnings,
            })
            request.session["search_history"] = history[:20]
            return redirect("ai_results")
    return render(request, "ask_ai.html", {
        "form": form,
        "search_history": _search_history(request),
    })



def ai_results(request):
    _discard_stale_ai_alerts(request)
    history = _search_history(request)
    history_id = request.GET.get("history")
    selected_search = next(
        (item for item in history if item.get("id") == history_id), None
    ) if history_id else None
    if history_id and selected_search is None:
        messages.error(request, "That search is no longer available.")
        return redirect("ask_ai")

    if selected_search:
        filters = selected_search["filters"]
        question = selected_search["question"]
        warnings = selected_search.get("warnings", [])
        request.session["last_filters"] = filters
        request.session["last_question"] = question
        request.session["last_warnings"] = warnings
    else:
        filters = request.session.get("last_filters")
        question = request.session.get("last_question", "")
        warnings = request.session.get("last_warnings", [])

    if filters is None:
        messages.info(request, "Ask AI a question to see matching person details.")
        return redirect("ask_ai")
    return render(request, "ai_results.html", {
        "results": services.apply_filters(filters),
        "filters": filters,
        "warnings": warnings,
        "question": question,
        "search_history": history,
        "active_history_id": (
            selected_search["id"] if selected_search
            else (history[0]["id"] if history else "")
        ),
    })



def export_report(request, fmt):
    builders = {
        "xlsx": (reports.build_xlsx,
                 "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        "docx": (reports.build_docx,
                 "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        "pdf": (reports.build_pdf, "application/pdf"),
    }
    if fmt not in builders:
        messages.error(request, "Unsupported report format.")
        return redirect("ask_ai")
    filters = request.session.get("last_filters")
    if filters is None:
        messages.error(request, "Run an AI search first, then export its results.")
        return redirect("ask_ai")
    builder, content_type = builders[fmt]
    response = HttpResponse(builder(services.apply_filters(filters)), content_type=content_type)
    response["Content-Disposition"] = f'attachment; filename="person_report.{fmt}"'
    return response
