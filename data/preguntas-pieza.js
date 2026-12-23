/* Extra questions for some pieces. The form shows them when the piece is chosen and the server
   (backend/Intake.php) reads this same file to check the answers: keep it valid JSON after «=».
   In Odoo each answer goes to the field x_menigar_<key> of the repair order; after a change here,
   run scripts/configurar_odoo.py --aplicar so Odoo gets the new fields and options.
   Questions agreed with the team on 25 Nov 2026. All have to be answered: since 23 Dec the ABS ones accept
   «No lo sé», so that whoever does not know does not have to make up an answer. */
window.MENIGAR_UNIT_QUESTIONS = {
  "abs": {
    "title": "Preguntas sobre el ABS / ESP",
    "questions": [
      {"key": "abs_testigo", "label": "¿Está el testigo de ABS encendido en el cuadro?", "options": [["si", "Sí"], ["no", "No"], ["nose", "No lo sé"]]},
      {"key": "abs_frena", "label": "¿Frena el coche correctamente?", "options": [["si", "Sí"], ["no", "No"], ["nose", "No lo sé"]]},
      {"key": "abs_fuga", "label": "¿Hay fuga de líquido hidráulico?", "options": [["si", "Sí"], ["no", "No"], ["nose", "No lo sé"]]}
    ]
  },
  "ecu": {
    "title": "Preguntas sobre la centralita de motor",
    "questions": [
      {"key": "ecu_arranca", "label": "¿El coche arranca?", "options": [["si", "Sí"], ["no", "No"], ["se_para", "Arranca y se para"]]}
    ]
  }
};
