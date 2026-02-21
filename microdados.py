import pandas as pd
import sys

# Forçar saída do terminal a usar UTF-8 para evitar caracteres estranhos
sys.stdout.reconfigure(encoding='utf-8')

# --- CONFIGURAÇÃO ---
caminho_arquivo = r'C:\Users\phili\OneDrive\Área de Trabalho\Microdados ENEM\microdados_enem_2024\DADOS\RESULTADOS_2024.csv'

# SUAS NOTAS EXATAS DE 2024 (Conforme você informou)
minhas_notas = {
    'NU_NOTA_LC': 596.6,
    'NU_NOTA_CH': 624.8,
    'NU_NOTA_CN': 660.2,
    'NU_NOTA_MT': 821.9,
    'NU_NOTA_REDACAO': 840.0
}

# Colunas que REALMENTE existem no arquivo (atualizado)
cols = [
    'NU_SEQUENCIAL', # Substitui a inscrição
    'CO_PROVA_MT', 'TX_RESPOSTAS_MT', 'TX_GABARITO_MT', 'NU_NOTA_MT',
    'CO_PROVA_CN', 'TX_RESPOSTAS_CN', 'TX_GABARITO_CN', 'NU_NOTA_CN',
    'CO_PROVA_CH', 'TX_RESPOSTAS_CH', 'TX_GABARITO_CH', 'NU_NOTA_CH',
    'CO_PROVA_LC', 'TX_RESPOSTAS_LC', 'TX_GABARITO_LC', 'NU_NOTA_LC',
    'NU_NOTA_REDACAO',
    'TP_LINGUA' # Importante para saber se você fez Inglês ou Espanhol
]

print(f"Iniciando busca pela impressão digital: {minhas_notas}")
print("Isso pode levar alguns minutos...")

try:
    chunk_size = 100000
    encontrado = False

    # Lê o arquivo em pedaços
    with pd.read_csv(caminho_arquivo, sep=';', encoding='latin-1', chunksize=chunk_size, usecols=cols) as reader:
        for i, chunk in enumerate(reader):
            
            # FILTRO: Procura linhas onde TODAS as notas batem
            # Usamos abs < 0.1 para evitar problemas de arredondamento
            candidato = chunk[
                (abs(chunk['NU_NOTA_MT'] - minhas_notas['NU_NOTA_MT']) < 0.1) &
                (abs(chunk['NU_NOTA_CN'] - minhas_notas['NU_NOTA_CN']) < 0.1) &
                (abs(chunk['NU_NOTA_CH'] - minhas_notas['NU_NOTA_CH']) < 0.1) &
                (abs(chunk['NU_NOTA_LC'] - minhas_notas['NU_NOTA_LC']) < 0.1) &
                (chunk['NU_NOTA_REDACAO'] == minhas_notas['NU_NOTA_REDACAO'])
            ]
            
            if not candidato.empty:
                print("\n" + "="*50)
                print("ENCONTRADO! VOCÊ ESTÁ AQUI:")
                print("="*50)
                
                registro = candidato.iloc[0]
                # Exibe um resumo para você confirmar
                print(f"ID Sequencial: {registro['NU_SEQUENCIAL']}")
                print(f"Gabarito MT: {registro['TX_GABARITO_MT']}")
                print(f"Suas Resp MT: {registro['TX_RESPOSTAS_MT']}")
                
                # SALVA TUDO num arquivo JSON limpo
                candidato.to_json('meus_dados_2024_oficial.json', orient='records', indent=4)
                print("\nSUCESSO: Dados salvos no arquivo 'meus_dados_2024_oficial.json'")
                encontrado = True
                break
            
            # Feedback de progresso
            if (i+1) % 5 == 0:
                print(f"Processadas {(i+1)*chunk_size} linhas...", end='\r')

    if not encontrado:
        print("\nVarredura completa. Nenhuma linha correspondeu exata e simultaneamente a todas as 5 notas.")
        print("Dica: Verifique se alguma nota está arredondada. O script usa tolerância de 0.1.")

except FileNotFoundError:
    print(f"Erro: Arquivo não encontrado no caminho especificado.")
except Exception as e:
    print(f"Erro inesperado: {e}")