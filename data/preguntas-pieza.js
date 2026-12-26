/* Extra questions for some pieces. The form shows them when the piece is chosen and the server
   (backend/Intake.php) reads this same file to check the answers: keep it valid JSON after «=».
   In Odoo each answer goes to the field x_menigar_<key> of the repair order; after a change here,
   run scripts/configurar_odoo.py --aplicar so Odoo gets the new fields and options.
   Questions agreed with the team on 25 Nov 2026. All have to be answered, and the ABS ones only with Sí or No:
   the team ruled out «No lo sé» on 23 Dec 2026. */
window.MENIGAR_UNIT_QUESTIONS = {
  "abs": {
    "title": "Preguntas sobre el ABS / ESP",
    "questions": [
      {"key": "abs_testigo", "label": "¿Está el testigo de ABS encendido en el cuadro?", "options": [["si", "Sí"], ["no", "No"]]},
      {"key": "abs_frena", "label": "¿Frena el coche correctamente?", "options": [["si", "Sí"], ["no", "No"]]},
      {"key": "abs_fuga", "label": "¿Hay fuga de líquido hidráulico?", "options": [["si", "Sí"], ["no", "No"]]}
    ]
  },
  "ecu": {
    "title": "Preguntas sobre la centralita de motor",
    "questions": [
      {"key": "ecu_arranca", "label": "¿El coche arranca?", "options": [["si", "Sí"], ["no", "No"], ["se_para", "Arranca y se para"]]}
    ]
  }
};
