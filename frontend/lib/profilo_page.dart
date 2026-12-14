import 'dart:convert';
import 'package:material_ui/material_ui.dart';
import 'package:http/http.dart' as http;

class ProfiloPage extends StatefulWidget {
  const ProfiloPage({super.key});

  @override
  State<ProfiloPage> createState() => _ProfiloPageState();
}

class _ProfiloPageState extends State<ProfiloPage> {
  List membri = [];

  final nomeController = TextEditingController();
  final etaController = TextEditingController();
  final pesoController = TextEditingController();
  final altezzaController = TextEditingController();

  String sessoScelto = 'M';
  String attivitaScelta = 'moderato';

  // Mappa dei 14 allergeni: chiave esatta per il backend -> etichetta con simbolo e maiuscola
  final Map<String, String> allergeniConSimbolo = {
    'glutine': '🌾 Glutine',
    'crostacei': '🦐 Crostacei',
    'uova': '🥚 Uova',
    'pesce': '🐟 Pesce',
    'arachidi': '🥜 Arachidi',
    'soia': '🫘 Soia',
    'latte': '🥛 Latte',
    'frutta_a_guscio': '🌰 Frutta a guscio',
    'sedano': '🥬 Sedano',
    'senape': '🟡 Senape',
    'sesamo': '🌱 Sesamo',
    'anidride_solforosa': '🍷 Anidride solforosa',
    'lupini': '🌼 Lupini',
    'molluschi': '🦪 Molluschi',
  };

  List<String> allergeniScelti = [];

  @override
  void initState() {
    super.initState();
    caricaMembri();
  }

  Future<void> caricaMembri() async {
    try {
      final url = Uri.parse('http://127.0.0.1:8000/utenti');
      final risposta = await http.get(url);
      if (risposta.statusCode == 200) {
        setState(() => membri = jsonDecode(risposta.body));
      }
    } catch (_) {}
  }

  Future<void> salvaMembro() async {
    if (nomeController.text.isEmpty ||
        etaController.text.isEmpty ||
        pesoController.text.isEmpty ||
        altezzaController.text.isEmpty) {
      return;
    }

    final url = Uri.parse('http://127.0.0.1:8000/utenti');
    final risposta = await http.post(
      url,
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode({
        'nome': nomeController.text,
        'sesso': sessoScelto,
        'eta': int.tryParse(etaController.text) ?? 25,
        'peso_kg': double.tryParse(pesoController.text) ?? 70.0,
        'altezza_cm': double.tryParse(altezzaController.text) ?? 175.0,
        'livello_attivita': attivitaScelta,
        'allergeni': allergeniScelti,
      }),
    );

    if (risposta.statusCode == 201 || risposta.statusCode == 200) {
      nomeController.clear();
      etaController.clear();
      pesoController.clear();
      altezzaController.clear();
      setState(() => allergeniScelti = []);
      caricaMembri();
    }
  }

  Future<void> eliminaMembro(int id) async {
    final url = Uri.parse('http://127.0.0.1:8000/utenti/$id');
    final risposta = await http.delete(url);
    if (risposta.statusCode == 204 || risposta.statusCode == 200) {
      caricaMembri();
    }
  }

  String _formattaAllergene(String chiave) {
    if (allergeniConSimbolo.containsKey(chiave)) {
      return allergeniConSimbolo[chiave]!;
    }
    if (chiave.isEmpty) return chiave;
    final pulito = chiave.replaceAll('_', ' ');
    return pulito[0].toUpperCase() + pulito.substring(1);
  }

  InputDecoration _stileInput(String label, IconData icona) {
    return InputDecoration(
      labelText: label,
      prefixIcon: Icon(icona, size: 18, color: const Color(0xFF64748B)),
      filled: true,
      fillColor: const Color(0xFFF8FAFC),
      isDense: true,
      enabledBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: const BorderSide(color: Color(0xFFE2E8F0)),
      ),
      focusedBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: const BorderSide(color: Color(0xFF10B981), width: 1.5),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final double kcalTotaliFamiglia = membri.fold(0.0, (sum, m) => sum + (m['tdee_kcal'] ?? 0));

    return Scaffold(
      body: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 920),
          child: SingleChildScrollView(
            padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 20),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          children: [
                            Container(
                              padding: const EdgeInsets.all(8),
                              decoration: BoxDecoration(
                                color: const Color(0xFF10B981).withOpacity(0.15),
                                borderRadius: BorderRadius.circular(10),
                              ),
                              child: const Icon(Icons.group, color: Color(0xFF10B981), size: 22),
                            ),
                            const SizedBox(width: 10),
                            const Text(
                              'Nucleo Familiare',
                              style: TextStyle(
                                fontSize: 24,
                                fontWeight: FontWeight.w800,
                                color: Color(0xFF0F172A),
                                letterSpacing: -0.5,
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 4),
                        const Text(
                          'Calcolo fabbisogno TDEE (Harris-Benedict) e vincoli allergeni',
                          style: TextStyle(color: Color(0xFF64748B), fontSize: 14),
                        ),
                      ],
                    ),
                    if (membri.isNotEmpty)
                      Container(
                        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
                        decoration: BoxDecoration(
                          color: const Color(0xFF0F172A),
                          borderRadius: BorderRadius.circular(12),
                        ),
                        child: Text(
                          'Target Famiglia: ${kcalTotaliFamiglia.round()} kcal/gg',
                          style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w700, fontSize: 13),
                        ),
                      ),
                  ],
                ),

                const SizedBox(height: 20),

                Container(
                  padding: const EdgeInsets.all(20),
                  decoration: BoxDecoration(
                    color: Colors.white,
                    borderRadius: BorderRadius.circular(16),
                    border: Border.all(color: const Color(0xFFE2E8F0)),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Text(
                        'Nuovo Membro',
                        style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700, color: Color(0xFF0F172A)),
                      ),
                      const SizedBox(height: 14),
                      Row(
                        children: [
                          Expanded(
                            flex: 2,
                            child: TextField(
                              controller: nomeController,
                              decoration: _stileInput('Nome (es. Marco)', Icons.person_outline),
                            ),
                          ),
                          const SizedBox(width: 12),
                          Expanded(
                            child: DropdownButtonFormField<String>(
                              initialValue: sessoScelto,
                              decoration: _stileInput('Sesso', Icons.wc),
                              items: const [
                                DropdownMenuItem(value: 'M', child: Text('Uomo (M)')),
                                DropdownMenuItem(value: 'F', child: Text('Donna (F)')),
                              ],
                              onChanged: (val) => setState(() => sessoScelto = val!),
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 12),
                      Row(
                        children: [
                          Expanded(
                            child: TextField(
                              controller: etaController,
                              keyboardType: TextInputType.number,
                              decoration: _stileInput('Età (anni)', Icons.cake_outlined),
                            ),
                          ),
                          const SizedBox(width: 12),
                          Expanded(
                            child: TextField(
                              controller: pesoController,
                              keyboardType: TextInputType.number,
                              decoration: _stileInput('Peso (kg)', Icons.monitor_weight_outlined),
                            ),
                          ),
                          const SizedBox(width: 12),
                          Expanded(
                            child: TextField(
                              controller: altezzaController,
                              keyboardType: TextInputType.number,
                              decoration: _stileInput('Altezza (cm)', Icons.height),
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 12),
                      DropdownButtonFormField<String>(
                        initialValue: attivitaScelta,
                        decoration: _stileInput('Livello di Attività Fisica (PAL)', Icons.directions_run),
                        items: const [
                          DropdownMenuItem(value: 'sedentario', child: Text('Sedentario (PAL 1.2)')),
                          DropdownMenuItem(value: 'leggero', child: Text('Leggero (PAL 1.375)')),
                          DropdownMenuItem(value: 'moderato', child: Text('Moderato (PAL 1.55)')),
                          DropdownMenuItem(value: 'attivo', child: Text('Attivo (PAL 1.725)')),
                          DropdownMenuItem(value: 'molto_attivo', child: Text('Molto attivo (PAL 1.9)')),
                        ],
                        onChanged: (val) => setState(() => attivitaScelta = val!),
                      ),
                      const SizedBox(height: 16),

                      const Text(
                        'Allergeni (Hard Constraint — Tolleranza Zero):',
                        style: TextStyle(fontSize: 13, fontWeight: FontWeight.w700, color: Color(0xFF334155)),
                      ),
                      const SizedBox(height: 8),
                      Wrap(
                        spacing: 8,
                        runSpacing: 8,
                        children: allergeniConSimbolo.entries.map((entry) {
                          final chiaveBackend = entry.key;
                          final etichettaVisiva = entry.value;
                          final sel = allergeniScelti.contains(chiaveBackend);

                          return FilterChip(
                            label: Text(etichettaVisiva),
                            selected: sel,
                            backgroundColor: const Color(0xFFF8FAFC),
                            selectedColor: const Color(0xFFFEE2E2),
                            checkmarkColor: const Color(0xFFDC2626),
                            side: BorderSide(color: sel ? const Color(0xFFFCA5A5) : const Color(0xFFE2E8F0)),
                            labelStyle: TextStyle(
                              fontSize: 13,
                              color: sel ? const Color(0xFF991B1B) : const Color(0xFF334155),
                              fontWeight: sel ? FontWeight.w700 : FontWeight.w500,
                            ),
                            onSelected: (val) {
                              setState(() {
                                val ? allergeniScelti.add(chiaveBackend) : allergeniScelti.remove(chiaveBackend);
                              });
                            },
                          );
                        }).toList(),
                      ),
                      const SizedBox(height: 18),
                      Align(
                        alignment: Alignment.centerRight,
                        child: FilledButton.icon(
                          onPressed: salvaMembro,
                          icon: const Icon(Icons.check, size: 18),
                          label: const Text('Aggiungi al Nucleo Familiare', style: TextStyle(fontWeight: FontWeight.bold)),
                          style: FilledButton.styleFrom(
                            backgroundColor: const Color(0xFF10B981),
                            padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 14),
                            shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
                          ),
                        ),
                      ),
                    ],
                  ),
                ),

                const SizedBox(height: 22),

                ...membri.map((m) {
                  final listaAllergeni = (m['allergeni'] as List)
                      .map((a) => _formattaAllergene(a.toString()))
                      .join('  •  ');
                  final macro = m['macro_giornalieri'];

                  return Container(
                    margin: const EdgeInsets.only(bottom: 12),
                    padding: const EdgeInsets.all(16),
                    decoration: BoxDecoration(
                      color: Colors.white,
                      borderRadius: BorderRadius.circular(16),
                      border: Border.all(color: const Color(0xFFE2E8F0)),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          children: [
                            CircleAvatar(
                              radius: 22,
                              backgroundColor: const Color(0xFFD1FAE5),
                              child: Text(
                                m['nome'][0].toUpperCase(),
                                style: const TextStyle(
                                  fontWeight: FontWeight.w800,
                                  color: Color(0xFF059669),
                                  fontSize: 16,
                                ),
                              ),
                            ),
                            const SizedBox(width: 12),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    '${m['nome']} (${m['sesso']}, ${m['eta']} anni)',
                                    style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 16, color: Color(0xFF0F172A)),
                                  ),
                                  Text(
                                    '${m['peso_kg']} kg • ${m['altezza_cm']} cm • PAL ${m['pal']}',
                                    style: const TextStyle(color: Color(0xFF64748B), fontSize: 13),
                                  ),
                                ],
                              ),
                            ),
                            IconButton(
                              icon: const Icon(Icons.delete_outline, color: Color(0xFFEF4444)),
                              onPressed: () => eliminaMembro(m['id']),
                            ),
                          ],
                        ),
                        const Divider(height: 22, color: Color(0xFFF1F5F9)),
                        Wrap(
                          spacing: 8,
                          runSpacing: 8,
                          children: [
                            _macroPill('${m['tdee_kcal'].round()} kcal', const Color(0xFF0F172A), Colors.white),
                            _macroPill('Carbo ${macro['carboidrati_g']}g', const Color(0xFFFEF3C7), const Color(0xFF92400E)),
                            _macroPill('Proteine ${macro['proteine_g']}g', const Color(0xFFE0F2FE), const Color(0xFF075985)),
                            _macroPill('Grassi ${macro['grassi_g']}g', const Color(0xFFD1FAE5), const Color(0xFF065F46)),
                          ],
                        ),
                        const SizedBox(height: 10),
                        Row(
                          children: [
                            Icon(
                              Icons.verified_user_outlined,
                              size: 15,
                              color: listaAllergeni.isEmpty ? const Color(0xFF10B981) : const Color(0xFFDC2626),
                            ),
                            const SizedBox(width: 6),
                            Expanded(
                              child: Text(
                                listaAllergeni.isEmpty
                                    ? 'Nessun allergene segnalato'
                                    : 'Allergeni bloccati: $listaAllergeni',
                                style: TextStyle(
                                  fontSize: 12,
                                  fontWeight: FontWeight.w600,
                                  color: listaAllergeni.isEmpty ? const Color(0xFF64748B) : const Color(0xFFDC2626),
                                ),
                              ),
                            ),
                          ],
                        ),
                      ],
                    ),
                  );
                }),
              ],
            ),
          ),
        ),
      ),
    );
  }

  Widget _macroPill(String testo, Color sfondo, Color testoColore) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
      decoration: BoxDecoration(color: sfondo, borderRadius: BorderRadius.circular(8)),
      child: Text(testo, style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: testoColore)),
    );
  }
}