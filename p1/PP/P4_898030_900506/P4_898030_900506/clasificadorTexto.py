#Autores: Ciro Fustero Zumeta (NIP: 900506) y Héctor Esteban Ortiz (NIP: 898030)
# Uso:
#   python clasificadorTexto.py -dir <zaguanDir> -output <resultsDir> [-model dense|lstm|transformer]

# Importaciones requeridas
import argparse, os, re, sys, unicodedata
import xml.etree.ElementTree as ET

# Configuración necesaria antes de importar keras/tensorflow/numpy
# Desactiva ciertas operaciones que aceleran la ejecución pero impiden la reproducibilidad
os.environ["TF_ENABLE_ONEDNN_OPTS"] = "0"
# Ocultamos warnings de configuración que pueden dar las librerías de keras
os.environ['TF_CPP_MIN_LOG_LEVEL'] = '2'

import numpy as np, pandas as pd, matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

from keras.models import Sequential 
from keras.optimizers import Adam 
from keras.layers import Dense, Embedding, LSTM, GlobalAveragePooling1D, TextVectorization
from keras.utils import set_random_seed, to_categorical 
try:
    from keras_nlp.layers import TransformerEncoder, TokenAndPositionEmbedding 
except ImportError: # keras_nlp se ha renombrado a keras_hub en versiones recientes
    from keras_hub.layers import TransformerEncoder, TokenAndPositionEmbedding 


# Variables globales
SEED = 0                 # Semilla de todos los generadores aleatorios
SEQUENCE_LENGTH = 200    # Longitud fija de las frases
TEST_FRACTION = 0.2      # Fracción de cada categoría reservada para test

# Número de épocas de entrenamiento de cada modelo. En el Transformer lo hemos dejado a 20 porque es suficiente para ver como converge el modelo
# La red densa aprende más despacio, por lo que necesita más épocas (80 como en el ejemplo proporcionado)
EPOCHS = {'dense': 160, 'lstm': 80, 'transformer': 20}

# Despues de analizar un poco los ficheros de zaguan hemos definido las siguientes categorías
CATEGORIES = {
    # Esta categoría junta informática, telecomunicaciones y electrónica:
    'informatica_telecomunicaciones': [r'informatic', r'telecomunicaci', r'electronic'],
    # Esta categoría junta todas las carreras de ciencias de la salud:
    'ciencias_salud': [r'enfermeria', r'medicin', r'terapia', r'nutricion',
                       r'odontolog', r'psicolog', r'optometria', r'deporte', r'actividad fisica',
                       r'educacion fisica', r'salud'],
    # Esta categoría junta todas las ingenierías, excepto informática, telecomunicaciones y electrónica:
    'ingenieria_industrial': [r'industrial', r'mecanic', r'mecatronic', r'electric'],
    # Esta categoría junta todo lo que tenga que ver con la alimentación, la veterinaria y el medio rural:
    'agroalimentaria_veterinaria': [r'veterinari', r'alimentos', r'agroalimentari', r'medio rural', r'forestal'],
    # Esta categoría junta todas las carreras de ciencias experimentales:
    'ciencias_experimentales': [r'quimic', r'fisica', r'matematic', r'biotecnolog', r'geolog', r'biolog',
                                r'ambientales'],
    # Esta categoría junta todas las carreras de ciencias sociales centradas en derecho y economía:
    'economia_derecho_empresa': [r'derecho', r'administracion', r'laboral', r'econom', 
                                 r'marketing', r'finanzas', r'turismo', r'empresa'],
    # Esta categoría junta todas las demás carreras de ciencias sociales:
    'educacion_sociales': [r'magisterio', r'maestro', r'educaci', r'periodismo',
                           r'geografia', r'sociolog'],
    # Esta categoría junta todas las carreras de arquitectura y construcción:
    'arquitectura_civil': [r'arquitectura', r'civil'],
    # Esta categoría junta todas las carreras de humanidades y artes:
    'humanidades_artes': [r'historia', r'ingles', r'filologia', r'filosofia', r'lenguas', r'clasicos',
                          r'\bartes?\b', r'musica', r'traduccion', r'humanidades'],
}

# Funcion que limpia el texto de caracteres no alfanuméricos y acentos, lo pasa a minúsculas y elimina espacios extras
def cleanTexts(texts):
    clean_texts = []
    for doc in texts:
        doc = ''.join(c for c in unicodedata.normalize('NFD', doc) if unicodedata.category(c) != 'Mn') # Quitamos acentos
        doc = re.sub(r'[^a-zA-Z0-9\s\n\t\r]', ' ', doc).lower() # Eliminamos caracteres no alfanuméricos y ponemos en minúsculas
        doc = re.sub(' +', ' ', doc).strip() # Eliminamos espacios duplicados
        clean_texts.append(doc)
    return clean_texts


# Función que extrae los datos de los ficheros XML de Zaguán
def readXml(path):
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError:
        return None
    # Listas para almacenar los valores de cada etiqueta, ya que un documento puede tener varios valores de un mismo campo
    titles, subjects, descriptions, tipos = [], [], [], []

    # Recorremos todas las etiquetas limpiando el namespace
    for elem in root.iter():
        if elem.text:
            tag_name = elem.tag.split("}")[-1].lower() # Limpiamos el namespace
            clean_text = " ".join(elem.text.split())

            # Recogemos los valores de cada etiqueta en la lista correspondiente.
            if clean_text:
                if tag_name == "title":
                    titles.append(clean_text)
                elif tag_name == "subject":
                    subjects.append(clean_text)
                elif tag_name == "description":
                    descriptions.append(clean_text)
                elif tag_name == "type":
                    tipos.append(clean_text)

    return {'Title': ' '.join(titles),
            'Description': ' '.join(descriptions),
            'Subjects': '|'.join(subjects),
            'Type': '|'.join(tipos),
            'File': os.path.basename(path)}

# Función que recorre un directorio y extrae los datos de todos los ficheros XML de Zaguán, devolviendo un dataframe con los resultados
def extraerDatos(directory):
    records = []
    # Recorremos el directorio y sus subdirectorios buscando ficheros XML
    for folder, _, files in os.walk(directory):
        # Ordenamos los ficheros para que la extracción sea reproducible
        for f in sorted(files):
            if f.lower().endswith('.xml'):
                record = readXml(os.path.join(folder, f))
                if record is not None: records.append(record)
    # Si no se han encontrado ficheros XML, salimos del programa con un mensaje de error
    if not records:
        sys.exit('No se han encontrado ficheros XML en ' + directory)
    return pd.DataFrame(records)


# Funcion que normaliza un texto eliminando acentos y pasando a minúsculas
def normalizar(text):
    return ''.join(c for c in unicodedata.normalize('NFD', text.lower()) if unicodedata.category(c) != 'Mn')

# Funcion que asigna una categoría a un documento a partir de sus palabras clave, usando las expresiones regulares definidas en CATEGORIES
def buscarCategoria(keys):
    for category, patterns in CATEGORIES.items():
        if any(re.search(p, key) for key in keys for p in patterns):
            return category
    return None

# Función que asigna una categoría a un documento a partir de sus palabras clave
def asignarCategoria(subjects):
    keys = [normalizar(s) for s in subjects.split('|') if s]
    # Primero se miran solo las palabras clave que indican el grado ("Graduado en", "Programa conjunto"),
    # que son las fiables. Si ninguna encaja, se miran todas las palabras clave del documento.
    degreeKeys = [k for k in keys if k.startswith('graduado en') or k.startswith('programa conjunto')]
    return buscarCategoria(degreeKeys) or buscarCategoria(keys)

# Función que construye el dataframe con los datos de los ficheros XML de Zaguán
def construirDataframe(directory):
    # Comprobamos si ya existe un fichero CSV con los datos extraídos, para no tener que volver a leer los XML
    csvPath = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'zaguan.csv')
    df = None

    # Si existe el fichero CSV, lo leemos y comprobamos que tiene las columnas necesarias para saber que nos sirve
    if os.path.exists(csvPath):
        cached = pd.read_csv(csvPath, keep_default_na=False)
        if {'Title', 'Description', 'Subjects', 'Type', 'File'} <= set(cached.columns):
            print('Usando la tabla ya extraída:', csvPath)
            df = cached
        else:
            print('La tabla guardada no sirve, se vuelve a extraer.')

    # Si no existe el fichero CSV o no sirve, extraemos los datos de los ficheros XML y los guardamos en un CSV para futuras ejecuciones
    if df is None:
        print('Leyendo los XML de', directory, '(puede tardar)...')
        df = extraerDatos(directory)
        df.to_csv(csvPath, index=False)
        print('Tabla guardada en', csvPath, '-', len(df), 'registros')

    isTfg = df['Type'].str.contains('TFG', case=False, na=False) # Solo trabajos de fin de grado modernos, osea los que tengan TFG en type
    if isTfg.any(): df = df[isTfg]

    df = df.copy()
    df['Text'] = df['Title'].fillna('') + '. ' + df['Description'].fillna('') # Guardamos título + descripción
    df['Category'] = df['Subjects'].apply(asignarCategoria) # Asignamos categoría a cada documento a partir de sus palabras clave
    df = df[df['Category'].notna()] # Filtramos los documentos que no tienen categoría asignada
    if df.empty: sys.exit('No se ha conseguido asignar categoría a ningún documento') # Si no hay documentos con categoría asignada, salimos del programa con un mensaje de error
    print('Documentos por categoría:\n' + df['Category'].value_counts().to_string())
    return df


# Función que divide el dataframe en dos conjuntos, uno de entrenamiento y otro de test, manteniendo la proporción que marca TEST_FRACTION
def repartirDataset(df, classes):
    # Usamos siempre la misma semilla para que la división sea reproducible
    rng = np.random.RandomState(SEED)
    trainIdx, testIdx = [], []
    for c in classes:
        idx = df.index[df['Category'] == c].to_numpy().copy()
        rng.shuffle(idx) # Mezclamos los índices de los documentos de cada categoría
        nTest = max(1, int(round(len(idx) * TEST_FRACTION))) # Nos quedaremos con los primeros 20% de cada categoría, asegurando de que al menos haya un documento de test por categoría
        testIdx.extend(idx[:nTest]); trainIdx.extend(idx[nTest:]) # Guardamos los índices de test y entrenamiento
    rng.shuffle(trainIdx); rng.shuffle(testIdx)
    return df.loc[trainIdx], df.loc[testIdx]

# Función que devuelve los datos de entrenamiento y test, limpios, segmentados y transformados a codificación numérica (enteros sin normalizar, como requiere la capa de embeddings)
# Si normalize es True (solo para la red densa), las Xs se pasan al rango 0-1
# Las categorías las convierte a la representación one-hot (Igual que en textClassifier__DataReader)
def dataReader(df, classes, normalize=False):
    trainingDataset, testDataset = repartirDataset(df, classes)
    classIds = {c: i for i, c in enumerate(classes)}

    # Limpiamos los textos de caracteres no alfanuméricos
    X_train = cleanTexts(trainingDataset['Text'].values)
    X_test = cleanTexts(testDataset['Text'].values)

    # Convertimos el texto en secuencias numéricas (el vocabulario se aprende solo con entrenamiento)
    # y las categorías a representación one-hot
    vectorizer = TextVectorization(max_tokens=None, output_mode='int', output_sequence_length=SEQUENCE_LENGTH)
    vectorizer.adapt(X_train)
    X_train = np.asarray(vectorizer(X_train)) # X será el array generado por TextVectorization, que contiene los índices de las palabras en el vocabulario aprendido
    X_test = np.asarray(vectorizer(X_test))
    y_train = to_categorical(trainingDataset['Category'].map(classIds).values, num_classes=len(classes)) # Y será la representación one-hot de las categorías, que es lo que requiere la función de pérdida CategoricalCrossentropy
    y_test = to_categorical(testDataset['Category'].map(classIds).values, num_classes=len(classes))

    # Si hay que normalizar las Xs, las pasamos al rango 0-1 (con el rango del entrenamiento para ambos conjuntos)
    if normalize:
        lo, hi = np.min(X_train), np.max(X_train)
        X_train = (X_train - lo) / (hi - lo)
        X_test = (X_test - lo) / (hi - lo)

    # Se devuelven las colecciones empaquetadas, la longitud de las frases de entrada y el tamaño del vocabulario
    return (X_train, y_train, X_test, y_test), len(X_train[0]), len(vectorizer.get_vocabulary())

# Función que construye el modelo denso, con la misma arquitectura que el ejemplo de textClassifier_Dense, pero con un número de categorías diferente en la capa final
def denseModel(nClasses):
    model = Sequential()
    model.add(Dense(32, activation='relu'))
    model.add(Dense(12, activation='relu'))
    model.add(Dense(nClasses, activation='softmax'))
    # Al ser una clasificación de múltiples categorías, la función de perdida es CategoricalCrossentropy (Igual que en textClassifier_Dense)
    model.compile(loss='CategoricalCrossentropy', optimizer=Adam(1e-4), metrics=['accuracy'])
    return model

# Función que construye el modelo LSTM, con la misma arquitectura que el ejemplo de textClassifier_LSTM, pero con un número de categorías diferente en la capa final
def lstmModel(vocSize, nClasses):
    EMBEDDINGS_SIZE = 100 # Número de dimensiones del vector de Embeddings.
    model = Sequential()
    model.add(Embedding(vocSize, EMBEDDINGS_SIZE, mask_zero=True)) # mask_zero hace que se cree una máscara indicando que posiciones son padding, esto evita que aprenda patrones de las casillas vacías
    model.add(LSTM(64))
    model.add(Dense(12, activation='relu'))
    model.add(Dense(nClasses, activation='softmax'))
    # Al ser una clasificación de múltiples categorías, la función de perdida es CategoricalCrossentropy (Igual que en textClassifier_LSTM)
    model.compile(loss='CategoricalCrossentropy', optimizer=Adam(1e-4), metrics=['accuracy'])
    return model

# Función que construye el modelo Transformer, con la misma arquitectura que el ejemplo de textClassifier_Transformer, pero con un número de categorías diferente en la capa final
def transformerModel(vocSize, textSize, nClasses):
    EMBEDDINGS_SIZE = 50 # Número de dimensiones del vector de Embeddings
    model = Sequential()
    # Esta instrucción muestra un warning porque la parte de embedding posicional no implementa el uso de máscara
    model.add(TokenAndPositionEmbedding(vocSize, textSize, EMBEDDINGS_SIZE, mask_zero=True))
    model.add(TransformerEncoder(32, num_heads=3))
    model.add(GlobalAveragePooling1D()) # Media de cada dimensión de la salida de las palabras, para pasarla a una capa densa
    model.add(Dense(12, activation='relu'))
    model.add(Dense(nClasses, activation='softmax'))
    # Al ser una clasificación de múltiples categorías, la función de perdida es CategoricalCrossentropy (Igual que en textClassifier_Transformer)
    model.compile(loss='CategoricalCrossentropy', optimizer=Adam(1e-4), metrics=['accuracy']) 
    return model

# Función que guarda una gráfica de evolución de error o precisión durante el entrenamiento
def guardarGraficosEntrenamiento(data, data2, label, label2, X_label, Y_label, fileName):
    plt.figure(figsize=(10, 5))
    plt.plot(data, label=label)
    if data2 is not None: plt.plot(data2, label=label2)
    plt.xlabel(X_label, fontsize=15)
    plt.ylabel(Y_label, fontsize=15)
    plt.legend()
    plt.savefig(fileName, bbox_inches='tight')
    plt.close()

# Función que genera la matriz de confusión
def matrizConfusion(yReal, yPred, nClasses):
    matrix = np.zeros((nClasses, nClasses), dtype=int)
    for real, pred in zip(yReal, yPred): matrix[real, pred] += 1
    return matrix

# Función que guarda la matriz de confusión en un archivo
def guardarMC(matrix, classes, fileName):
    width = max(len(c) for c in classes)
    with open(fileName, 'w', encoding='utf-8') as f:
        # Guardamos la matriz de confusión en un archivo de texto, con las categorías
        f.write('Matriz de confusión (filas = categoría real, columnas = categoría predicha)\n\nCategorías:\n')
        for i, c in enumerate(classes): f.write('  %d: %s\n' % (i, c))
        f.write('\n' + ' ' * (width + 2) + ' '.join('%6d' % i for i in range(len(classes))) + '\n')
        for i, c in enumerate(classes):
            f.write('%-*s  %s\n' % (width, c, ' '.join('%6d' % v for v in matrix[i])))
        f.write('\nPor categoría:\n')
        # Guardamos la precisión y recall por categoría (Para saber que categoría da más problemas al modelo)
        for i, c in enumerate(classes):
            tp, col, row = matrix[i, i], matrix[:, i].sum(), matrix[i, :].sum()
            f.write('  %-*s  precision=%.3f  recall=%.3f  documentos=%d\n'
                    % (width, c, tp / col if col else 0.0, tp / row if row else 0.0, row))

# Función que entrena y evalúa el modelo, guardando los resultados en un directorio para facilitar la comparacion con otros modelos
def probarModelo(model, data, classes, epochs, outputDir):
    os.makedirs(outputDir, exist_ok=True)
    X_train, y_train, X_test, y_test = data

    print('Entrenando el modelo...')
    history = model.fit(X_train, y_train, epochs=epochs, batch_size=64, validation_split=0.2, verbose=2)

    # Estructura del modelo (Lo hemos sacado de "commonFuntions.py" imprime un resumen de la estructura del modelo)
    lines = []; model.summary(print_fn=lambda x: lines.append(x))
    with open(os.path.join(outputDir, 'modelo.txt'), 'w', encoding='utf-8', errors='ignore') as f:
        f.write('\n'.join(lines) + '\n')

    # Generamos y guardamos las graficas de la evolución del error y de la precisión durante el entrenamiento
    guardarGraficosEntrenamiento(history.history['loss'], history.history['val_loss'], 'Training Loss', 'Validation Loss',
                      'Epoch', 'Error', os.path.join(outputDir, 'error.jpg'))
    guardarGraficosEntrenamiento(history.history['accuracy'], history.history['val_accuracy'], 'Training Accuracy',
                      'Validation Accuracy', 'Epoch', 'Precision', os.path.join(outputDir, 'precision_evolucion.jpg'))

    # Sacamos la precisión del modelo con los datos de test
    scores = model.evaluate(X_test, y_test, verbose=0)
    with open(os.path.join(outputDir, 'precision.txt'), 'w', encoding='utf-8') as f:
        f.write('Precision del modelo: {:.2%}\n'.format(scores[1]))
    print('Precision del modelo: {:.2%}'.format(scores[1]))

    # Sacamos y guardamos la matriz de confusion con las prediciones
    yPred = np.argmax(model.predict(X_test, verbose=0), axis=1)
    guardarMC(matrizConfusion(np.argmax(y_test, axis=1), yPred, len(classes)), classes,
                  os.path.join(outputDir, 'confusion.txt'))
    print('Resultados guardados en', outputDir)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Clasificador de TFG de Zaguán por campo profesional.')
    parser.add_argument('-dir', required=True, help='directorio con los ficheros XML de Zaguán')
    parser.add_argument('-output', required=True, help='directorio donde se guardan los resultados')
    parser.add_argument('-model', choices=['dense', 'lstm', 'transformer'], default='transformer', help='modelo a entrenar (por defecto transformer)')
    args = parser.parse_args()
    os.makedirs(args.output, exist_ok=True)

    set_random_seed(SEED) # Fijamos las semillas de los generadores de números aleatorios para tener reproducibilidad
    df = construirDataframe(args.dir)
    classes = sorted(df['Category'].unique())
    data, textSize, vocSize = dataReader(df, classes, normalize=(args.model == 'dense')) # La red densa necesita las Xs normalizadas, los modelos con embeddings requieren enteros

    # Construimos el modelo elegido con el argumento -model
    if args.model == 'dense': model = denseModel(len(classes))
    elif args.model == 'lstm': model = lstmModel(vocSize, len(classes))
    else: model = transformerModel(vocSize, textSize, len(classes))
    probarModelo(model, data, classes, EPOCHS[args.model], args.output)