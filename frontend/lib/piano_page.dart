import 'dart:convert';
import 'package:material_ui/material_ui.dart';
import 'package:http/http.dart' as http;

class PianoPage extends StatefulWidget {
  const PianoPage({super.key});

  @override
  State<PianoPage> createState() => _PianoPageState();
}

class _PianoPageState extends State<PianoPage> {
  Map<String, dynamic>? datiPiano;
  List membriFamiglia = [];
  bool caricamento = false;
  int giornoSelezionato = 0; // 0 = Lunedì ... 6 = Domenica
  final Set<String> pastiCucinati = {}; // Traccia i pasti già cucinati nella sessione

  @override
  void initState() {
    super.initState();
    _inizializza();
  }

  Future<void> _inizializza() async {
    await caricaMembri();
    await generaPiano();
  }

  // Legge i membri della famiglia per calcolare il fattore di scala S_k = TDEE_k / T*
  Future<void> caricaMembri() async {
    try {
      final res = await http.get(Uri.parse('http://127.0.0.1:8000/utenti'));
      if (res.statusCode == 200) {
        setState(() {
          membriFamiglia = jsonDecode(res.body);
        });
      }
    } catch (_) {}
  }

  // Chiama il solutore Google OR-Tools su FastAPI (POST /piano/genera)
  Future<void> generaPiano() async {
    setState(() => caricamento = true);
    try {
      final res = await http.post(
        Uri.parse('http://127.0.0.1:8000/piano/genera'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({}),
      );
      if (res.statusCode == 200) {
        setState(() {
          datiPiano = jsonDecode(res.body);
          pastiCucinati.clear();
          caricamento = false;
        });
      } else {
        setState(() => caricamento = false);
      }
    } catch (_) {
      setState(() => caricamento = false);
    }
  }

  // Chiama POST /pasti/{recipe_id}/cucina per scalare gli ingredienti dalla dispensa
  Future<void> segnaComeCucinato(String chiavePasto, Map<String, dynamic> ricetta) async {
    final int? dbId = ricetta['db_id'];
    final String nomeRicetta = ricetta['nome'] ?? 'Pasto';

    if (dbId == null) return;

    try {
      final res = await http.post(
        Uri.parse('http://127.0.0.1:8000/pasti/$dbId/cucina'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({
          'num_persone': membriFamiglia.isEmpty ? 1 : membriFamiglia.length,
        }),
      );

      if (!mounted) return;

      if (res.statusCode == 200) {
        setState(() => pastiCucinati.add(chiavePasto));
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text('✅ "$nomeRicetta" cucinato! Ingredienti scalati dalla dispensa.'),
            backgroundColor: const Color(0xFF10B981),
          ),
        );
      } else {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text('⚠️ Endpoint /pasti/$dbId/cucina non ancora attivo sul backend (${res.statusCode})'),
            backgroundColor: const Color(0xFFF59E0B),
          ),
        );
      }
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Errore di connessione al server Python.'),
          backgroundColor: Color(0xFFEF4444),
        ),
      );
    }
  }

  // Calcola il fattore di ripartizione individuale S_k = TDEE_k / T*
  double _fattoreScalaMembro(Map<String, dynamic> membro) {
    if (membriFamiglia.isEmpty) return 1.0;
    final double tdeeTotale = membriFamiglia.fold(0.0, (sum, m) => sum + (m['tdee_kcal'] ?? 0));
    if (tdeeTotale <= 0) return 1.0 / membriFamiglia.length;
    final double tdeeSingolo = (membro['tdee_kcal'] ?? 0).toDouble();
    return tdeeSingolo / tdeeTotale;
  }

  @override
  Widget build(BuildContext context) {
    final List giorni = datiPiano?['piano_settimanale'] ?? [];
    final String modalita = datiPiano?['modalita_risoluzione'] ?? 'strict';
    final double tempoMs = (datiPiano?['tempo_esecuzione_ms'] ?? 0).toDouble();
    final Map<String, dynamic>? giornoCorrente =
        giorni.isNotEmpty && giornoSelezionato < giorni.length ? giorni[giornoSelezionato] : null;

    return Scaffold(
      body: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 920),
          child: Padding(
            padding: const EdgeInsets.fromLTRB(24, 20, 24, 0),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                // HEADER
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
                              child: const Icon(Icons.calendar_month_rounded, color: Color(0xFF10B981), size: 22),
                            ),
                            const SizedBox(width: 10),
                            const Text(
                              'Piano Settimanale',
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
                        Text(
                          datiPiano == null
                              ? 'Ottimizzazione 7 giorni con Google OR-Tools'
                              : 'Generato in ${tempoMs.toStringAsFixed(1)} ms • Modalità: $modalita',
                          style: const TextStyle(color: Color(0xFF64748B), fontSize: 14),
                        ),
                      ],
                    ),
                    FilledButton.icon(
                      onPressed: caricamento ? null : generaPiano,
                      icon: const Icon(Icons.auto_awesome, size: 18),
                      label: const Text('Rigenera Piano', style: TextStyle(fontWeight: FontWeight.bold)),
                      style: FilledButton.styleFrom(
                        backgroundColor: const Color(0xFF10B981),
                        foregroundColor: Colors.white,
                        padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 14),
                        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
                      ),
                    ),
                  ],
                ),

                // BANNER AVVISO CONSTRAINT RELAXATION (Se la dispensa era vuota/insufficiente)
                if (datiPiano != null && modalita != 'strict') ...[
                  const SizedBox(height: 14),
                  Container(
                    padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
                    decoration: BoxDecoration(
                      color: const Color(0xFFFEF3C7),
                      borderRadius: BorderRadius.circular(12),
                      border: Border.all(color: const Color(0xFFFCD34D)),
                    ),
                    child: const Row(
                      children: [
                        Icon(Icons.info_outline, color: Color(0xFFD97706), size: 20),
                        SizedBox(width: 10),
                        Expanded(
                          child: Text(
                            'Constraint Relaxation attiva: la dispensa non copriva tutti i pasti, il solutore ha ampliato la tolleranza calorica (±10%) e aggiornato la Lista Spesa.',
                            style: TextStyle(fontSize: 12.5, color: Color(0xFF92400E), fontWeight: FontWeight.w600),
                          ),
                        ),
                      ],
                    ),
                  ),
                ],

                const SizedBox(height: 16),

                // SELETTORE GIORNI DELLA SETTIMANA (Lunedì -> Domenica)
                if (giorni.isNotEmpty)
                  SizedBox(
                    height: 44,
                    child: ListView.separated(
                      scrollDirection: Axis.horizontal,
                      itemCount: giorni.length,
                      separatorBuilder: (_, _) => const SizedBox(width: 8),
                      itemBuilder: (context, index) {
                        final g = giorni[index];
                        final bool attivo = index == giornoSelezionato;
                        return ChoiceChip(
                          label: Text(g['giorno_nome'] ?? 'Giorno ${index + 1}'),
                          selected: attivo,
                          selectedColor: const Color(0xFF0F172A),
                          backgroundColor: Colors.white,
                          side: BorderSide(color: attivo ? const Color(0xFF0F172A) : const Color(0xFFE2E8F0)),
                          labelStyle: TextStyle(
                            color: attivo ? Colors.white : const Color(0xFF334155),
                            fontWeight: FontWeight.w700,
                            fontSize: 13,
                          ),
                          onSelected: (_) => setState(() => giornoSelezionato = index),
                        );
                      },
                    ),
                  ),

                const SizedBox(height: 16),

                // RIEPILOGO CALORICO DEL GIORNO SELEZIONATO
                if (giornoCorrente != null) ...[
                  Container(
                    padding: const EdgeInsets.all(14),
                    decoration: BoxDecoration(
                      color: Colors.white,
                      borderRadius: BorderRadius.circular(14),
                      border: Border.all(color: const Color(0xFFE2E8F0)),
                    ),
                    child: Row(
                      mainAxisAlignment: MainAxisAlignment.spaceAround,
                      children: [
                        _statGiorno('Calorie Giorno', '${(giornoCorrente['kcal_totali'] ?? 0).round()} kcal', const Color(0xFF0F172A)),
                        _statGiorno('Proteine', '${giornoCorrente['macro_totali']?['proteine_g'] ?? 0} g', const Color(0xFF0284C7)),
                        _statGiorno('Carboidrati', '${giornoCorrente['macro_totali']?['carboidrati_g'] ?? 0} g', const Color(0xFFD97706)),
                        _statGiorno('Grassi', '${giornoCorrente['macro_totali']?['grassi_g'] ?? 0} g', const Color(0xFF059669)),
                      ],
                    ),
                  ),
                  const SizedBox(height: 14),
                ],

                // ELENCO DEI 3 PASTI DEL GIORNO (Colazione, Pranzo, Cena)
                Expanded(
                  child: caricamento
                      ? const Center(child: CircularProgressIndicator())
                      : giornoCorrente == null
                          ? const Center(child: Text('Nessun piano disponibile. Clicca su "Rigenera Piano".'))
                          : ListView(
                              padding: const EdgeInsets.only(bottom: 20),
                              children: [
                                _cardPasto('colazione', '🌅 COLAZIONE', giornoCorrente['pasti']?['colazione']),
                                const SizedBox(height: 12),
                                _cardPasto('pranzo', '☀️ PRANZO', giornoCorrente['pasti']?['pranzo']),
                                const SizedBox(height: 12),
                                _cardPasto('cena', '🌙 CENA', giornoCorrente['pasti']?['cena']),
                              ],
                            ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  Widget _statGiorno(String label, String val, Color col) {
    return Column(
      children: [
        Text(val, style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800, color: col)),
        const SizedBox(height: 2),
        Text(label, style: const TextStyle(fontSize: 11.5, color: Color(0xFF64748B))),
      ],
    );
  }

  Widget _cardPasto(String categoria, String etichettaCategoria, Map<String, dynamic>? ricetta) {
    if (ricetta == null) return const SizedBox.shrink();

    final String chiavePasto = 'g${giornoSelezionato}_$categoria';
    final bool giaCucinato = pastiCucinati.contains(chiavePasto);
    final List ingredienti = ricetta['ingredienti'] ?? [];
    final int numPersone = membriFamiglia.isEmpty ? 1 : membriFamiglia.length;

    return Container(
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(
          color: giaCucinato ? const Color(0xFF10B981) : const Color(0xFFE2E8F0),
          width: giaCucinato ? 1.5 : 1.0,
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          // Intestazione Pasto + Tasto "Segna come Cucinato"
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      etichettaCategoria,
                      style: const TextStyle(
                        fontSize: 11,
                        fontWeight: FontWeight.w800,
                        color: Color(0xFF10B981),
                        letterSpacing: 0.6,
                      ),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      ricetta['nome'] ?? '',
                      style: const TextStyle(
                        fontSize: 17,
                        fontWeight: FontWeight.w800,
                        color: Color(0xFF0F172A),
                      ),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      '${(ricetta['kcal'] ?? 0).round()} kcal/porzione  •  P: ${ricetta['macro']?['proteine_g']}g  C: ${ricetta['macro']?['carboidrati_g']}g  G: ${ricetta['macro']?['grassi_g']}g',
                      style: const TextStyle(fontSize: 12.5, color: Color(0xFF64748B), fontWeight: FontWeight.w500),
                    ),
                  ],
                ),
              ),
              const SizedBox(width: 12),
              giaCucinato
                  ? Container(
                      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
                      decoration: BoxDecoration(
                        color: const Color(0xFFD1FAE5),
                        borderRadius: BorderRadius.circular(10),
                      ),
                      child: const Row(
                        children: [
                          Icon(Icons.check_circle, color: Color(0xFF059669), size: 18),
                          SizedBox(width: 6),
                          Text('Cucinato', style: TextStyle(color: Color(0xFF065F46), fontWeight: FontWeight.bold)),
                        ],
                      ),
                    )
                  : FilledButton.icon(
                      onPressed: () => segnaComeCucinato(chiavePasto, ricetta),
                      icon: const Icon(Icons.restaurant_menu, size: 16),
                      label: const Text('Segna come Cucinato', style: TextStyle(fontWeight: FontWeight.bold, fontSize: 12.5)),
                      style: FilledButton.styleFrom(
                        backgroundColor: const Color(0xFF0F172A),
                        foregroundColor: Colors.white,
                        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
                        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
                      ),
                    ),
            ],
          ),

          const Divider(height: 22, color: Color(0xFFF1F5F9)),

          // Ingredienti totali per la famiglia
          Text(
            'Ingredienti totali ($numPersone ${numPersone == 1 ? 'persona' : 'persone'}):',
            style: const TextStyle(fontSize: 12.5, fontWeight: FontWeight.w700, color: Color(0xFF334155)),
          ),
          const SizedBox(height: 8),
          Wrap(
            spacing: 8,
            runSpacing: 6,
            children: ingredienti.map((ing) {
              final double qtaTotale = (ing['quantita'] ?? 0).toDouble() * numPersone;
              return Container(
                padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
                decoration: BoxDecoration(
                  color: const Color(0xFFF8FAFC),
                  borderRadius: BorderRadius.circular(8),
                  border: Border.all(color: const Color(0xFFE2E8F0)),
                ),
                child: Text(
                  '${ing['nome']}: ${qtaTotale.round()} ${ing['unita']}',
                  style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: Color(0xFF334155)),
                ),
              );
            }).toList(),
          ),

          // Ripartizione porzioni individuali per ciascun membro della famiglia (S_k = TDEE_k / T*)
          if (membriFamiglia.length > 1) ...[
            const SizedBox(height: 14),
            Container(
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: const Color(0xFFF0FDF4),
                borderRadius: BorderRadius.circular(10),
                border: Border.all(color: const Color(0xFFBBF7D0)),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text(
                    'Porzionatura Individuale (scalata sul TDEE di ciascun membro):',
                    style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: Color(0xFF166534)),
                  ),
                  const SizedBox(height: 6),
                  ...membriFamiglia.map((m) {
                    final double sk = _fattoreScalaMembro(m);
                    final int kcalMembro = ((ricetta['kcal'] ?? 0).toDouble() * numPersone * sk).round();
                    final String dettagliGrammi = ingredienti
                        .where((ing) => ing['nome'] != 'acqua')
                        .map((ing) {
                          final g = ((ing['quantita'] ?? 0).toDouble() * numPersone * sk).round();
                          return '${ing['nome']} $g${ing['unita']}';
                        })
                        .join(', ');

                    return Padding(
                      padding: const EdgeInsets.only(top: 4),
                      child: Text(
                        '• ${m['nome']} (${(sk * 100).round()}% • ~$kcalMembro kcal): $dettagliGrammi',
                        style: const TextStyle(fontSize: 12, color: Color(0xFF14532D)),
                      ),
                    );
                  }),
                ],
              ),
            ),
          ],
        ],
      ),
    );
  }
}